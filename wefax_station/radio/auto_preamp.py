"""P.AMP automatique (2.8.8) : suivre le fading sans dégrader la réception.

Principe, en clair
------------------
Monter le préampli ne fait pas « plus de signal » : il amplifie AUSSI le bruit. Il n'améliore
le rapport signal/bruit (SNR) que si le bruit propre du récepteur domine le bruit de bande
(petite antenne, site calme, bande haute). Sur 7 MHz le soir, le bruit de bande domine souvent
et P.AMP 2 n'apporte rien… sauf de l'intermodulation.

Donc on ne suppose rien : on ESSAIE et on MESURE.

1. Le SNR est lissé et comparé à sa valeur de référence des dernières minutes.
2. Fading détecté (SNR en chute de 4 dB ou sous le seuil du mode) → essai du cran supérieur
   (P.AMP 1 → 2, ou 0 → 1). Après stabilisation de l'AGC, on mesure :
   - gain ≥ 1,5 dB → on garde ;
   - sinon → retour au cran précédent et pas de nouvel essai avant 5 min (le préampli
     ne sert à rien à ce moment-là).
3. Signal revenu (SNR proche de la référence pendant 1 min, ou S-mètre fort) → on redescend
   d'un cran, en vérifiant que le SNR ne chute pas ; s'il chute, on remonte et on n'y touche
   plus pendant 10 min.
4. Surcharge (OVF) → descente immédiate, sans essai.
5. Si l'opérateur change lui-même le P.AMP, l'automatisme se met en pause 15 min.
6. 2.9.2 — pendant le tracé d'une carte, chaque commutation marquait l'image (saut de niveau) : aucun essai
   de descente, un essai de montée au plus toutes les 3 min, après 3 mesures en fading, et le cran n'était
   gardé que pour un gain d'au moins 3 dB. Le 19/11, le P.AMP oscillait entre 1 et 2 toutes les 30 à 40 s
   pendant les cartes DWD (gains de +2,2 dB seulement, S-mètre S9+9).
   2.14.5 : le démodulateur FM est insensible au niveau ; essai possible toutes les 60 s après 2 mesures
   en fading, toujours gardé seulement au-delà de 3 dB, descente permise (mesurée, annulée si le SNR baisse).

7. 2.15.4 — mesure encadrée. Comparer le SNR avant / après une commutation mélange l'effet du préampli et
   celui du fading (le 29/11 à 10:46 et 10:48 sur DDK3 : « P.AMP 2 gardé, +3,5 dB », puis « inutile » quelques
   minutes plus tard ; à 7,9 MHz le bruit de bande domine, le préampli ne peut presque rien). Tout résultat
   qui donnerait raison au cran le plus HAUT est vérifié : retour au cran précédent, nouvelle mesure, et
   l'écart est pris par rapport à la moyenne des deux mesures qui encadrent l'essai (une pente de fading
   s'annule). À écart égal, le cran le plus bas est gardé (moins de bruit amplifié, moins d'intermodulation).
8. 2.15.4 — signal stable au cran de base : essai du cran inférieur (jusqu'à P.AMP 0) au plus une fois par
   demi-heure et par station ; gardé s'il ne fait pas perdre 1,5 dB (perte vérifiée par mesure encadrée).
   Le réglage de l'opérateur reste la référence : il est rétabli au changement de station.

Le module est purement logique (aucune E/S) : `step()` renvoie le cran à appliquer ou None.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from statistics import median as _median

THRESHOLD_DB = {"RTTY": 12.0, "WEFAX": 10.0}  # SNR en dessous duquel le décodage devient fragile
FADE_DROP_DB = 4.0
KEEP_GAIN_DB = 1.5
SETTLE_S = 6.0  # AGC + premier bloc audio après commutation
MEASURE_S = 14.0
MIN_DWELL_S = 20.0
FUTILE_COOLDOWN_S = 300.0
# 2.36.0 — délai allongé à chaque essai inutile de suite sur la même fréquence. Du 12 au 22/12 chez F4NMK : 410
# changements de cran, ≈ 105 essais de montée, 10 gains confirmés. Un gain confirmé, ou 3 h sans essai, remet à 5 min.
FUTILE_STEPS_S = (300.0, 900.0, 2700.0, 3600.0)
FUTILE_FORGET_S = 10800.0
STEPDOWN_HOLD_S = 600.0
RECOVER_S = 60.0
MANUAL_PAUSE_S = 900.0
# 2.14.5 — règles de carte assouplies. Le démodulateur FM de la 2.14 est insensible au niveau : au banc, un
# saut de +10 dB (commutation du P.AMP sans AGC) ne marque qu'une ligne (erreur 14 → 20 sur 255), une baisse
# de 10 dB ou un trou de 200 ms aucune. Les 3 min entre deux essais laissaient passer la plupart des fadings,
# et la descente était interdite : carte DDH3 du 28/11 18:00, P.AMP 2 gardé à 18:00:43 puis plus aucun
# contrôle pendant 19 min alors que le signal passait de « fort » à « rien ».
CHART_KEEP_GAIN_DB = 3.0  # inchangé : sous 3 dB le P.AMP oscillait pour rien (19/11, +2,2 dB)
CHART_TRIAL_GAP_S = 60.0  # 2.9.2 : 180 s
CHART_FADED_TICKS = 2  # 2.9.2 : 3 (≈ 12 s de fading confirmé, tick de 6 s)
# 2.9.7 — un gain énorme juste après des essais inutiles est la fin du fading, pas le préampli. Le 19/11 à
# 17:30 (GYA3) : essais de 17:12 et 17:19 à +0,2 et +0,3 dB, puis « P.AMP 2 gardé : SNR 0,0 → 9,6 dB »
# alors que la référence était à 11,1 dB : le signal revenait simplement.
PLAUSIBLE_GAIN_DB = 6.0
# 2.14.3 — garde-fou rendu systématique. Le 28/11 à 12:06 (GYA4, carte en cours), premier essai : « P.AMP 2
# gardé : SNR 0,0 → 28,8 dB (+28,8) », mesuré du fond d'un fading à sa fin ; le P.AMP 2 est resté à S9+7.
# Un préampli n'améliore le SNR que si le bruit propre du récepteur domine : quelques dB, jamais 28.
# Au-delà de MAX_PREAMP_GAIN_DB, ou au-delà de PLAUSIBLE_GAIN_DB depuis un SNR de départ non mesurable,
# la hausse est attribuée au retour du signal, comme après des essais inutiles (2.9.7).
MAX_PREAMP_GAIN_DB = 10.0
UNMEASURABLE_SNR_DB = 1.0
# 2.9.8 — signal confortable : aucun essai de montée. Le 19/11 à 18:00:53 (DDK3, analyse de 18:00), essai de
# P.AMP 2 à SNR 31,4 dB (référence 39,4) : SNR −23,8 dB pendant l'essai, image marquée pour rien.
COMFORT_MARGIN_DB = 10.0
FUTILE_MEMORY_S = 1800.0
STRONG_RAW = 150  # ≈ S9+20 sur l'IC-705
OVERLOAD_RAW = 185
BELOW_TRIAL_DELAY_S = 120.0  # 2.15.4 — signal stable depuis 2 min avant d'essayer le cran sous la base
BELOW_RETRY_S = 1800.0


@dataclass
class AutoPreamp:
    mode: str = "WEFAX"
    base_level: int = 1
    ema: float | None = None
    history: deque = field(default_factory=lambda: deque(maxlen=60))  # (t, snr lissé)
    phase: str = "IDLE"  # IDLE | SETTLE_UP | MEASURE_UP | SETTLE_DOWN | MEASURE_DOWN
    phase_t: float = 0.0
    before_snr: float = 0.0
    before_level: int = 1
    samples: list = field(default_factory=list)
    last_action_t: float = -1e9
    no_up_until: float = -1e9
    no_down_until: float = -1e9
    paused_until: float = -1e9
    recovered_since: float | None = None
    expected_level: int | None = None
    boosted_by_auto: bool = False
    events: list = field(default_factory=list)
    recent: deque = field(default_factory=lambda: deque(maxlen=3))  # SNR bruts récents
    faded_ticks: int = 0
    trial_in_chart: bool = False
    trial_snr: float = 0.0  # 2.15.4 — mesure au cran essayé, avant vérification au cran précédent
    trial_level: int = 1
    trial_dir: str = ""
    no_below_until: float = -1e9
    futile_times: deque = field(default_factory=lambda: deque(maxlen=10))  # 2.9.7 : (t, mode) des essais inutiles, gardés au changement de mode

    station: object = None  # 2.36.0 — fréquence écoutée ; (échecs de suite, dernier échec, pas d'essai avant) par fréquence
    futile_by_station: dict = field(default_factory=dict)

    # ------------------------------------------------------------ utilitaires
    def set_station(self, key):
        """Nouvelle fréquence : son propre délai d'essai de montée reprend."""
        self.station = key
        self.no_up_until = self.futile_by_station.get(key, (0, -1e9, -1e9))[2]

    def _futile(self, now):
        """Essai de montée inutile : prochain essai repoussé. Renvoie le délai en minutes."""
        n, last, _until = self.futile_by_station.get(self.station, (0, -1e9, -1e9))
        n = 1 if now - last > FUTILE_FORGET_S else n + 1
        wait = FUTILE_STEPS_S[min(n, len(FUTILE_STEPS_S)) - 1]
        self.no_up_until = now + wait
        self.futile_by_station[self.station] = (n, now, self.no_up_until)
        return int(wait // 60)

    def set_mode(self, mode: str):
        mode = "RTTY" if str(mode).upper().startswith("RTTY") else "WEFAX"
        if mode != self.mode:
            self.mode = mode
            self.reset()

    def reset(self):
        self.ema = None
        self.history.clear()
        self.phase = "IDLE"
        self.samples = []
        self.recent.clear()
        self.faded_ticks = 0
        self.recovered_since = None
        self.expected_level = None
        self.boosted_by_auto = False
        self.no_below_until = -1e9

    def reference(self) -> float | None:
        """SNR « normal » de la station : médiane haute des 5 dernières minutes."""
        if len(self.history) < 4:
            return None
        vals = sorted(v for _, v in self.history)
        return vals[int(len(vals) * 0.7)]

    def _log(self, now, text):
        self.events.append((now, text))
        del self.events[:-20]
        # 2.9.3 — compteur total : la liste est plafonnée à 20, l'appelant ne doit pas se fier à sa longueur
        self.events_total = getattr(self, "events_total", 0) + 1

    def _act(self, now, level, text):
        self.last_action_t = now
        self.expected_level = level
        self._log(now, text)
        return level

    # ------------------------------------------------------------------ cœur
    def step(self, now: float, snr_db: float | None, level: int, s_raw: int = 0, ovf: bool = False,
             chart_active: bool = False):
        """Un appel par tick (≈ 6 s). Renvoie le cran P.AMP à appliquer, ou None.
        chart_active : une carte WEFAX est en cours de tracé (règles plus calmes, voir point 6)."""
        level = int(level)
        # l'opérateur a touché au P.AMP lui-même → pause
        if self.expected_level is not None and level != self.expected_level and self.phase == "IDLE":
            self.paused_until = now + MANUAL_PAUSE_S
            self.boosted_by_auto = False
            self._log(now, f"P.AMP {level} choisi par l'opérateur : automatisme en pause 15 min")
        self.expected_level = level

        # surcharge : priorité absolue, pas d'essai
        if ovf or s_raw > OVERLOAD_RAW:
            self.phase = "IDLE"
            if level > 0 and now - self.last_action_t > 5:
                self.no_up_until = now + FUTILE_COOLDOWN_S
                self.boosted_by_auto = level - 1 > self.base_level
                return self._act(now, level - 1, f"Surcharge (OVF) → P.AMP {level - 1}")
            return None

        if snr_db is None:
            return None
        self.ema = snr_db if self.ema is None else 0.5 * self.ema + 0.5 * snr_db
        self.recent.append(float(snr_db))
        if now < self.paused_until:
            return None

        # ---- essai en cours ------------------------------------------------
        if self.phase.startswith("SETTLE_"):
            if now - self.phase_t >= SETTLE_S:
                self.phase = "MEASURE_" + self.phase[len("SETTLE_"):]
                self.phase_t = now
                self.samples = []
            return None
        if self.phase in ("MEASURE_UP", "MEASURE_DOWN", "MEASURE_BACK"):
            self.samples.append(snr_db)
            if now - self.phase_t < MEASURE_S or len(self.samples) < 2:
                return None
            after = sorted(self.samples)[len(self.samples) // 2]
            if self.phase == "MEASURE_BACK":
                return self._conclude_bracket(now, after)
            gain = after - self.before_snr
            up = self.phase == "MEASURE_UP"
            self.phase = "IDLE"
            self.ema = after
            if up:
                keep_db = CHART_KEEP_GAIN_DB if self.trial_in_chart else KEEP_GAIN_DB
                recent_futile = any(m == self.mode and now - t <= FUTILE_MEMORY_S for t, m in self.futile_times)
                implausible = gain > MAX_PREAMP_GAIN_DB or (
                    gain > PLAUSIBLE_GAIN_DB and (recent_futile or self.before_snr < UNMEASURABLE_SNR_DB)
                )
                if gain >= keep_db and implausible:
                    if recent_futile and gain <= MAX_PREAMP_GAIN_DB:
                        why = "mais les essais précédents n'apportaient rien"
                    else:
                        why = f"hausse de {gain:.1f} dB impossible pour un préampli"
                    # 2.9.7 — mesure faussée par la remontée du signal : rien n'est attribué au préampli
                    self.boosted_by_auto = True
                    if self.trial_in_chart:
                        # pas de commutation de plus pendant la carte (elle marquerait l'image) : le cran reste
                        # jusqu'au STOP, puis la descente normale le ramène au réglage de base
                        self._log(
                            now,
                            f"P.AMP {level} : SNR {self.before_snr:.1f} → {after:.1f} dB, {why} : c'est le fading qui "
                            "remonte, pas le préampli. Cran laissé pour l'instant, retour au réglage de base quand le "
                            "signal sera stable (1 min)",
                        )
                        self.last_action_t = now
                        self._futile(now)
                        return None
                    self._futile(now)
                    self.boosted_by_auto = self.before_level > self.base_level
                    return self._act(
                        now,
                        self.before_level,
                        f"P.AMP {level} : SNR {self.before_snr:.1f} → {after:.1f} dB, {why} : c'est le fading qui "
                        f"remonte → retour P.AMP {self.before_level}",
                    )
                if gain >= keep_db:
                    # 2.15.4 — résultat favorable au cran haut : vérifié au cran précédent (mesure encadrée)
                    return self._start_bracket(
                        now, after, level, "UP",
                        f"P.AMP {level} : SNR {self.before_snr:.1f} → {after:.1f} dB (+{gain:.1f}) → vérification "
                        f"au P.AMP {self.before_level} (le fading peut fausser l'écart)",
                    )
                wait_min = self._futile(now)
                self.futile_times.append((now, self.mode))
                self.boosted_by_auto = self.before_level > self.base_level
                return self._act(
                    now,
                    self.before_level,
                    f"P.AMP {level} inutile (SNR {gain:+.1f} dB, bruit de bande dominant) → retour P.AMP "
                    f"{self.before_level}, nouvel essai dans {wait_min} min",
                )
            # descente
            if gain <= -KEEP_GAIN_DB:
                # 2.15.4 — la perte peut venir du fading : vérifiée en remontant (mesure encadrée)
                return self._start_bracket(
                    now, after, level, "DOWN",
                    f"P.AMP {level} : SNR {gain:+.1f} dB → vérification au P.AMP {self.before_level}",
                )
            self.boosted_by_auto = level > self.base_level
            if level < self.base_level:
                self._log(now, f"P.AMP {level} suffit (SNR {gain:+.1f} dB) : bruit de bande dominant, préampli inutile")
            else:
                self._log(now, f"Signal revenu : P.AMP {level} conservé (SNR {after:.1f} dB)")
            self.last_action_t = now
            return None

        # ---- repos : alimente la référence ----------------------------------
        self.history.append((now, self.ema))
        while self.history and now - self.history[0][0] > 300:
            self.history.popleft()
        ref = self.reference()
        dwell = max(MIN_DWELL_S, CHART_TRIAL_GAP_S) if chart_active else MIN_DWELL_S
        if now - self.last_action_t < dwell:
            return None
        thr = THRESHOLD_DB[self.mode]

        faded = self.ema < thr or (
            ref is not None and self.ema < ref - FADE_DROP_DB and self.ema < thr + COMFORT_MARGIN_DB
        )
        self.faded_ticks = self.faded_ticks + 1 if faded else 0
        need_ticks = CHART_FADED_TICKS if chart_active else 2
        # deux mesures consécutives en fading : le niveau est posé, la comparaison avant/après est juste
        if self.faded_ticks >= need_ticks and level < 2 and now >= self.no_up_until and s_raw < STRONG_RAW:
            self.trial_in_chart = bool(chart_active)
            self.faded_ticks = 0
            self.recovered_since = None
            self.before_snr = sorted(list(self.recent)[-2:])[0] if len(self.recent) >= 2 else snr_db
            self.before_level = level
            self.phase = "SETTLE_UP"
            self.phase_t = now
            ref_txt = f", référence {ref:.1f} dB" if ref is not None else ""
            return self._act(now, level + 1, f"Fading : SNR {self.ema:.1f} dB{ref_txt} → essai P.AMP {level + 1}")

        # ---- signal revenu : redescendre vers le réglage de base -------------
        # 2.14.5 — aussi pendant une carte (2.9.2 : jamais) : la descente est mesurée et annulée si le SNR baisse
        # 2.27.5 — tout cran au-dessus du réglage de base redescend, qu'il ait été posé par un essai ou rétabli par
        # une relève (le choix de l'opérateur met l'automatisme en pause 15 min, voir plus haut). Le 13/12 chez
        # F4NMK, un essai de P.AMP 2 lancé à 10:52:16 pendant une relève (DDK6 → DDK3 → DDK6) a été oublié au
        # retour sur DDK6 (remise à zéro au changement de fréquence, « posé par l'automatisme » perdu) : P.AMP 2
        # est resté plus de 30 min sur un signal à S9+20.
        if level > self.base_level and now >= self.no_down_until:
            good = s_raw >= STRONG_RAW or (ref is not None and self.ema >= ref - 1.0 and self.ema >= thr + 3)
            if good:
                self.before_snr = snr_db
                if self.recovered_since is None:
                    self.recovered_since = now
                if now - self.recovered_since >= RECOVER_S or s_raw >= STRONG_RAW:
                    self.recovered_since = None
                    self.before_snr = sorted(list(self.recent)[-2:])[0] if len(self.recent) >= 2 else snr_db
                    self.before_level = level
                    self.phase = "SETTLE_DOWN"
                    self.phase_t = now
                    return self._act(now, level - 1, f"Signal revenu → essai retour P.AMP {level - 1}")
            else:
                self.recovered_since = None

        # ---- 2.15.4 : signal stable au cran de base → essai du cran inférieur ----
        # 2.32.5 — cet essai n'est qu'une exploration : jamais pendant une carte ou un bulletin texte. Le 19/12, P.AMP 0
        # essayé en pleine carte DDH3 (18:10, SNR −4 dB pendant 25 s) et en plein bulletin DDK2 (23:21, −8,9 dB) :
        # autant de lignes et de caractères perdus pour une économie de préampli qui peut attendre le prochain trou.
        if (
            level == self.base_level
            and level > 0
            and not chart_active
            and not faded
            and now >= self.no_below_until
            and ref is not None
            and len(self.history) >= 6
            and now - self.history[0][0] >= BELOW_TRIAL_DELAY_S
            and self.ema >= ref - 1.0
            and now - self.last_action_t >= BELOW_TRIAL_DELAY_S
        ):
            self.no_below_until = now + BELOW_RETRY_S
            self.recovered_since = None
            self.before_snr = float(_median(list(self.recent)[-2:])) if len(self.recent) >= 2 else float(snr_db)
            self.before_level = level
            self.trial_in_chart = bool(chart_active)
            self.phase = "SETTLE_DOWN"
            self.phase_t = now
            return self._act(
                now, level - 1,
                f"Signal stable (SNR {self.ema:.1f} dB) → essai P.AMP {level - 1} : un préampli inutile amplifie "
                "le bruit de bande et l'intermodulation",
            )
        return None

    # ------------------------------------------------------- mesure encadrée
    def _start_bracket(self, now, trial_snr, trial_level, direction, text):
        self.trial_snr = float(trial_snr)
        self.trial_level = int(trial_level)
        self.trial_dir = direction
        self.phase = "SETTLE_BACK"
        self.phase_t = now
        return self._act(now, self.before_level, text)

    def _conclude_bracket(self, now, back_snr):
        """Cran essayé comparé à la moyenne des deux mesures au cran précédent (avant et après l'essai)."""
        self.phase = "IDLE"
        self.ema = back_snr
        diff = self.trial_snr - 0.5 * (self.before_snr + back_snr)
        lv, tl = self.before_level, self.trial_level
        seen = f"P.AMP {lv} : {self.before_snr:.1f} puis {back_snr:.1f} dB, P.AMP {tl} : {self.trial_snr:.1f} dB"
        if self.trial_dir == "UP":
            keep_db = CHART_KEEP_GAIN_DB if self.trial_in_chart else KEEP_GAIN_DB
            if keep_db <= diff <= MAX_PREAMP_GAIN_DB:
                self.boosted_by_auto = True
                self.futile_by_station.pop(self.station, None)
                return self._act(now, tl, f"P.AMP {tl} gardé : {diff:+.1f} dB confirmés ({seen})")
            wait_min = self._futile(now)
            self.futile_times.append((now, self.mode))
            self.boosted_by_auto = lv > self.base_level
            self._log(now, f"P.AMP {tl} inutile après vérification ({diff:+.1f} dB ; {seen}) : c'était le fading → "
                           f"P.AMP {lv} gardé, nouvel essai dans {wait_min} min")
            self.last_action_t = now
            return None
        if diff <= -KEEP_GAIN_DB:
            self.no_down_until = now + STEPDOWN_HOLD_S
            self.boosted_by_auto = lv > self.base_level
            self._log(now, f"Descente refusée : P.AMP {tl} confirmé moins bon ({diff:+.1f} dB ; {seen}) → P.AMP {lv} "
                           "pour 10 min")
            self.last_action_t = now
            return None
        self.boosted_by_auto = tl > self.base_level
        return self._act(now, tl, f"P.AMP {tl} suffit après vérification ({diff:+.1f} dB ; {seen}) : la perte venait "
                                  "du fading")
