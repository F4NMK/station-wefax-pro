"""Aide des lignes voisines du décodeur à deux dimensions (dsp/sequence2d.py) : poids appris (2.54.0).

Pour chaque point, ce qu'annoncent les 5 lignes du dessus et les 5 du dessous, sur 9 points de part et d'autre, donne une chance
qu'il soit blanc. La ligne elle-même n'est jamais regardée : l'aide ne peut pas lui répéter son propre bruit. Jusqu'à la 2.53, les
poids étaient posés à la main (2 lignes de chaque côté, tout droit) ; ils sont maintenant mesurés.

Apprentissage : morceaux de 17 cartes allemandes reçues nettes en décembre 2026, retournés et étirés, réémis par simulation avec du bruit
(−4 à +12 dB), du fading et des trajets multiples (0,15 à 3 ms). Le voisinage est trop petit (19 × 11 points) pour contenir un chiffre
entier : il reconnaît la direction d'un trait, pas une valeur.

Jugé sur de vrais enregistrements, contre la même carte reçue nette ailleurs (ressemblance sur 100, avant → après) : DDH3 du 27/12
avec bruit ajouté, 3 dB 87,6 → 88,6 ; 0 dB 84,7 → 86,3 ; −3 dB 78,4 → 81,3. GYA3 du 27/12 : 22,3 → 22,9. GYA1 du 29/12 : 57,9 → 57,7.
"""

import base64
import time
import zlib

import cv2
import numpy as np

REACH_ROWS, REACH_PX, FILTERS = 5, 9, 24
LIMIT = 8.0  # log-cote la plus forte que les voisines peuvent donner
BLOCK = 128  # lignes calculées ensemble (mémoire)
_W = (
    "c-nM(1$5h3w{_Z-+Z2;DV7B01>B@FeW@c{6%nVcJPRiUSZQ76>li&*MKxxX%%$+hbw*%$h-+SNx-kZ*R@`@xYYk65dI_K`Q_dZeJ3FGz6@xt;PXk<-iN5*yq"
    "$IQKqMZ|B;7wP?tdx@L$CB7?Jin+)Bq<;tFbsfnONS2hi9z->BVKm%3KPz2iai+61%3veeQk272V3{tnLVf)brUI(ydP?qv1<V}kl645I&d;H4Sbh2mDc!&&"
    "Yfo&Yj>4VPTebmg$b5m_<*FVAoMQ$thglceZSDk<{9EKcbVo~dtq{}MF$T`TrTOp5VM{x31$LqT<inD~{<S6lpX2|&!v6o?e6)q1ow>*r=Ck+`W6H-y6Sr-h"
    "108b>fd|TAp#%oT;$YtD!t^E9N#3z^amJ8ufsTDh8=0+gL}0%%+|nR(p|DMi#EcLF8lsB~D~*I<QWXnj?BndPrn@>r&hWnTe8EOjFL{fuE8B>ui;jTxf(rJT"
    "7pF{v74ayO$?pe;%;l)2=Ji5VZ!75|T!3b=Wj*8RL|(^7c-w;>{BWXBY(vmbnj&@=Y%tkNviHI7WKlwIx<G9;2dGlujIS-9&GZs#6K_#@#zvmT;iN@A?=5XI"
    "TiO#H*dbIO)STVmdPLV3XxHz6h54)&wKhJEE+PL6Bl#KBaLZ|zhe|-5$v+GSGbZB0bSqtYTCwa1CLZ2_`Q&|HJ#r6hiz>hgacPzj6{Fad#ue_WXz<!g<Q~wL"
    "vhv%c>)?f9AUbc2W%4P=OagbgO}3(r?FkEQzt}fX^UyLXRUbi)k)E3V9fkjmPT2p%>VLQ7(L{MBBJ{o2F$#Bv?ZA#iV-x0~qIeA%&%9+ef#qa2UMpW@_cJ5o"
    "kE5dO2-MYd6&S@<L<Qxy^u6hItVV&gewBgCq>y}++lmG-6HzmC-80ntg5RN3Hr0`92tAbIGN6lt-BbqM5Dket4Rq)|y$P*j7J|;=X=9Fim^Vx4Cs^d!WK(L9"
    "_qmk8j%U_T$uT|90Qk@|64hjuy0_7ZLVd##rnqSZULY9x<=)D1i(u!d#`suHfc!u$6g@gwR~RfsK2ky>xdEWL_kC<Uy#c2aCbgJ0Me8XQB5%kku#0sRdyqwB"
    "qAe1QMLyUvvk(%*2+vh*hSE0>t-Q^wArCXxXO;sK*aa@YJa!yv0lOPY(6s}z0(sJez-KH3da2X2_tv)HAbP=J+f&3ct-+tP4zBk;GV^kope~q!ui;O*6XapK"
    "qV^8lSMmgxX&cYb>;#<`_9FfgkN?e@<i8xl)|gGp(_A&kw-x{Jj5MVYg`-B<SmLelyZ#86p^T8aDsC!M5yX#dP5;l<@1C@E3uD@VZu)YbMXra$S+=8ZF%vH~"
    "#^I(tYX!C(Guzo)YVNrPiml2Lw$P7Jq-Co))^GxLG?G%`tOv`i<Ys2Mj+XQ|4eTSQ(TC*+Fo&g4-HbuxOI>U9g|8ze5PwJ?J+!I1DO~&tX9!8uU08$aPt9XH"
    "!}%2E_CryObG{P>FjZAGFi$@3^zqfxQ!;gw$@?s(fyZrrgvwHXz)1MovR8Tln7~W#mcSfU^AA>rkvZ}RB`IenblR>#D|eFKWk$?7v489XJUeh5w+c+;=Le36"
    "HepWeY<d!EgLZTE?e$;|nk!WB9OI7#UTSr6+va^!zTqlvn{uCGxVh{tnC)N?&t);?y(Nv5HYjga{(!tfxv%A1EsS)V4#7n>Cl{4C#?i@<WFyfD>VWfH;D4j="
    "KQZ}hr2cC^UcMFEB2-bgqgS>PoX&QLqitWg2exS25&Dd~Q6Q*%&2{Hl#BQ;@R5w^obn%`dZ?IJ{($@z^T>VjXrXgKM`{GUu#^LUoOYLB7?Wvw~O(+^$*7Qcc"
    "Z@f*kg!NEAt~gyn%#i15y#g;JQo3zQld4g(@O&c+OTp4uBTB-;WNRt_hU4j;8t!K5Q)05P+SCEI6CBhs_qHtB+tGBuDZ@A>9TgCE;<NBvX`9vE#fSxbE3@FM"
    "4l0}K(!0srGCJ6YVJveksZlTJ!D5!Q#avV_t)IiU0_~K=bXoQeIn$Jd7Fgba@?;0nM84Pa*=?m-mLhzd>jSZvo-EUz4{oC{z`p|l)Qg+Tl`?*&>$7k9X3QK*"
    "u5N;|$ooz^j#s$qTc1Idoy2|Pa_pTr78Is0lIQ&msOiK;F;1X#s@Oj;T8od)_AaI;5S!_i_MY~hWDTaSG?rdbp*{Sc_=NpaWd8rzX`Cj8E0vV3)MsV_ngn+v"
    "%r+I>D}(ev?W2|?G$+o=!iL&VN6jS(whkO>tj}IRmAFAdMQ}H#qP#)B4|m8}BBv;;gxwjBAtnkjW3BC6WkOY<Hdq{f(zMFDk7y{J%G@Mx^R=Va$~}dRtIB6A"
    "wsv1Si~7i4HspgyCNX{iFA{y|FSxUO!Cc!nMZL?fp=R+tz#!0hWsePUzLnWY=E-<w)(EK+pm2BChhHlpB3=%z-|U{EEwo1P-Gy~v2-u2Sn)Wff=)3SLFX5pS"
    "m9@n@PEAu+iAPkAX$@#Zb~2p?!`zLz%~|_Xo{{C)68eqS6SzUKN9q(Y#}(myDC~EtzB=Y~b{x^1E6Mgjozbw2L~=podf#l!DVK0uu!}fK`y?+16+theD!ChV"
    "c7$;+m|duIbPC>qhsx9Q7v${^r025Adi*|f0;&Q_+BPLjPUx0+#1;qh%&HjRh1`G4oWCN6(7uK24>ZI*`TpE=d#3G!!|X8F_QLygOEd}((z3J+ZL`)qm?g$Y"
    "mrS&I3ipOeW5>dunX+63v{@)dX!J0H&OBO93ADj~@NGbsn6ID@vU9x*y@>LrE&NSprxkgjcZu}XR9?HO-4CQ$;;1HK0$C3xlWxmLqJL~E^+bvRbpVv^(=>fW"
    "ek;G@rz;1|^>qvB=JFv-f>+c!`HJY3lchm^7H;KVnU9cXT=fIaoVom>_%eZ^u53%1b_oyjjS7~MI}2UKiNt-=oS1Z_PjbV+Ah`%$B7e6`UvDy;akdI9Rz2!H"
    "{N7VbZi}mun{Wq>_3ZN0lW7c<2l5Er1^H7sYjBMg8E|5QH!~xAeOvrNo}j&uP8qu5abiDJarZYo)|P2g#h&VzAfs8d5`ox2qN%KCR+8izYIDJ%#DlX`TcInj"
    "5_`qX&N~{TMf%(Lx=<^HSa&X5CVsR21u2C6Eu;Q@mafbNKl>cWo?Q}d1T(1Lvx@{c^;evsAErg&?lMP=BNmEob%a*Un(oeqwW$}N6Zu9Rtep<l(0<p7Y1aZN"
    "fn&I&g4EgZRb)t%%8mvDO+%R*ps%&9wib^I5}K92<oi>ef!oNMhQ$Mfm1vf|l|Sd5O_YF@#KCF<Z67YD9a3TeC!28|-m4yy`}q^`D?=S}zxWM0=!2#`>P?|h"
    "psCyq1H~wn*PdasQYKJUUZ`!0nUHac`YJ^U&-{0Zo@9!AM7^k{%HK^Bgqh}7mE!q+%29HbHQA7gcT!6|tBB)ipDmF}6Dgj`5^kxttq<@|8)|5^vWG}Vg|+^f"
    "Vu5wDs3-INX0eWZQrXNOkyrUo@jCojJ)W_})j=L1U$C5{|4@qJ1o5WQmY63tpi?}BeP?hHS@oW98{`uftEOe{Aiqgvi4)>QEj3rdk=kT_HhC(#iQhSI2)?TP"
    "m@R)n3IBr?#s#k66`o#vEB!G%+roQlsdw{^sHNow8Y4Cp4l8=OsHKs7Js>D~9vhw<THo(e!#y3dzRORrLoFKEhoj{8q2Fs6eh^3(Hbh<Y4HqqhjT|D}7Usj<"
    "dM$gnDYxQF%Ner1@QGhQ1jW*tO`SrtU<R;hU=`~VI{P!^D&VSXsj!!@iBsff<!^X`%1rH~YZIBT-|e-+-efJgJO0(#*VG(WG}Kfs5}iGtrEb0`VFq8+e4Xr("
    "aha)|JzLxzQw;Y&uPrM#)CH5wC5apC4QG&Pif$40!Dyittjt^_rnA??b><xS&ea|DqP9?Bu@S7nxCk~!F1XB+Bo34e<Y!X?I~<0wyxWdOQ9pwUa0V5GUr>VX"
    "I^4lGA)bH;x(T>Wt+ouNnL_(G8l5(`=9bZ6^nEL`(o~v0K^)<`>3v8V303)1N>d8NW85fEjrs14Av^e@^)1-dIV<VEbU}a5qkmuVn>I=J<P&6}$oh<%ZOUlu"
    "CC0nzXWU5aEoOQ9dWz$dq>C>G_5S1fjGS;*iu0f`h(?9sbRrGBG2gO;%iaBwVTrMd|E<u6m;&u+f&kb?#`UJQ8Ka5Sgjs0AaPW6uHdS9r5u)8)=;r)aejjW`"
    "7v}Dhzrx-I5k5EXW`=_r@R+$G?*P-J(M)-CneFBZbJih?fPKt9IGjCX`kXV3dPA0y^lNX(l+e<j%#_p=*{>edKg1<zj<4$d?7u?}M|)92@XY-OvCfoWIzc1A"
    "8)rqt;qjg?x+eZ6)~?nR9ALspql@Drh$GAn6h`-fK5)i-0=H1Sd=v20dY0`#Kc=scb*NXdNkl8QK5B}dQ>(!Ms-@Oko3462#iT5g8>F)n;Zklk_my(75$t>P"
    "%y8f1!~Lms+8`~~OA!wDEpIKZAy~@xwhyuWtE;&}bf&ulpj?$gIrP^E{a?KBfAYxSbxL#j^1eJI*t*(J+EW}y9U}eIvJP-U3#veCCUL>fN*q}^wyo(4(>C@Q"
    "-2$`(hrzrJbIj{3wb^?7AfZ|a{a@9$)_TV-t8g1sg}>=aa68z^uqcV(byy5$P?NzRd`e!1JE~p1Q}lKH*L7EkFD%V<G*x6K1C2UZu`)e`@-vIo4stIwOfmBv"
    "scZNwD8}ZwHTtFDDloaLJNt_zaaHDY&OYBo`GBdDvRdBk+b5j|+vQy03f{^)6l<WmFf5?v6k7jF{3u3X1(0O@2^yi^GEoZ0v(1TuU8<nXkQ?L-$bLuK5KXJ>"
    "P{zadVD#{Q;qDs7%f!iAWudWlM9MTw*H)q0%usz9ZnXEPkSsgoOG;R7p}cy*r)m$GlT(#B(lmuldEgxD8X<deZeV`yuHdY^&v|F^dlj@PXqMMAzerw_a{WMk"
    "W}7TzEXm6(Fl~$|s9b>aTm?%v{hwS({s(U1-?3V<`Bp*Xrc3!X3SQ*5$(<ZH0nY>?P-EhKdP<;v9x9;oxsA0po-b&bKdPWduyo!DZ>%U}KG(I7m&lg_byEzk"
    "Pf8=XM&MAOf8Nc!nt9^_3;Ef6YfwO+!Vg7=BZVH=s>F#?&EMsF>W;`!*bwLex|@HcL{B_@jePB2uC^C1;cwW;-{H3r8$HFa+iC!P_%MIGr-)}7eW&~du}#JY"
    "^{l2URTY`9Cam!k#j3Zh`x$W?77mq_(ab%rw7GTVv1}qKqS5FLdT9GZ?XuBa3OI@0l21c;ECO`oMsi)5Bx(an<2u?(*_`$h_I@1XBz7XI&aS0P*lF|!Y{(^|"
    "G*r>?3CWJ2y`H0E!e{Qg4cR-}T2+XqyZM^ic5^XYD%TfTZG{px*$z7569b7a6DA})MfJ#=WNlQJXepJpU1H7)ADAI<4I5-jv8_T+a*i}Bus;8Do*WpY<tx+h"
    "gzO*Ip&z@}e_t(>w_2-{H$KGjWasVH7&S|t8F<asMKwT#?jG?IebzFUv9PVQF+L0V0G#CpqG$HS3CW4$6Ml1K+m>;PqZ}%P0$><(9Zm9^@wV&+oCB@qw%QE|"
    "dG<Ek6SSXu0;<}Mp>xazSk@fL5zJnqE7_N29YatBM|(5@j^gf7LtuaSm^ngt$WfdSx}&iaVY-M8a?L}XU<&tz%dnjZzr;A1IJUp;9NJ?&X0E}U;u6U)W|%1&"
    "L^It$(BH$?g?tdWBSb1imC~8T@M?U-SQ!rl8h|j5SPNwHNTw2;&&=bm1;T_L;yt;S{EIZ&bH($*UC#oEPRugXUHFi$1vhxV<y->=O5wnCZGd`MZYZuwA44TM"
    "GoyQ<S|A;aVG`U5xzM~`w=MHf-UzK>@UyhjeaSb{1HnWh8YX7Wg>S$}a2?xxAA}Ja&fmV}aY6q;7rBhwU1;PEH}U=h_&;P#@?SgI^W+wqAQXN&=p{AA^|g0-"
    ")3^Lqke|Cc*jDbOm5Pg!CX1X>n@MNd!dM7FJ>OW*R^g!%kv~H%EmqeC36rE9I$9_N2hi2@$C<Wle{jrm);gb0R)X@v+&MTP@8B`tMIIl&PJc1p;Y(r$W)Dae"
    "a@N7mau>f&%MdcOG1@&(f;1a@b8eex{s5K5?;vW^N69;}<Ec8Hb^KCkGCreBkp^cp4k7MbalqPPVhN9_Vg*6+L20!xf{C<N;PT*hR0sS{^og7ft3{RdmqCk+"
    "7T;32a!z;Li)=#npuR`Pf?dQA`@Imam`s&msxjr@KstdapdO{|w?Y|`0v{my!|}R4+#NO=jYo&!YB1DvkX&Q&l2N|p*0MrlIEkuGU9~)d+f8F_Hm(G8vMngR"
    "`y@;@rNGu80hoo=xojXuN)O6vJ*`V_le}>S*Ec5@xbg-CZ)pPpE@i1YMn0td2L$&6i)sk|A#dXM38a>*_S3rM{+vHzbIpxQ^EU>AK`qcNSVlZ8FVCG4vl~40"
    "R3Zju93>OsiMX!ZE_xr6$G)I6N}@KK9>P;1!isZ8&SUp@A!z=XV;2^J<!motqJAL{5koAe;#X$=OvK;~I>eOqO`tje%~ckTA<A(x5q8c+E6LT+V<~Gf5R~&d"
    "A4il_oN3X*+L%sKD*McP4YWh~a)4PRZu9g2CEXg?*}s&WCrl4Sgw}?sYJn0Syd*u<ZYuSHRfrN)U9b~eUL{divVV&k?`fj_&bL*~fsX1Q+R#8_)gPRwRpDp&"
    "#=8^1Z)p<ya(zwmm~=;Zszk_})iLTSEnIn{^~vj-D`{mkJt@ZZfHe^dA6Ps1PUlw3a|E_&YlFu%LTeH1oafKKp>-fGyQ^`JVJpVBVYq&ybGLTiZ})D-!@M^P"
    "S4c{2ua(|3T-nZC23;MGLlrcM`-7VVeyD7J<x&4<pAfhzS2uhoT99kZLtvaPO}$f)N+090?57;%6R<tp-rGKgjnvKvjn(P=K4oTLxMakU!N_2$KANn;zCh!-"
    "dZa*IWDDs6s;r%q9tdN#If|f(axvK+*ejleV?A}4>WGK+Gg^?ZT^$ro{ovmf!rZ&n(pm=pNFExXL99h!#>7m?9B=q&-AIJ^0d1l-#N9)#r}L|$m2H~AT1vY>"
    "ugDmHDl#i0?~o0s*^-{@vF-*gr3}CwJZAYa*^J)C)YnhQI%_S-RgJix<2SuETh(6j!}x{*L+UK`WT(u5q57S~cQO&U&^op_c_Kq(g5D7^%LuDBHs_H-88&)9"
    "$IVgRMYmz*@>WJA?5x9_M32nA&fj%6)EamTc?OFOiC)ri|9H`=)xs0hwNw@NMZ*Tr6*S}D8j8l3)3;HiV5U|eZx<#@rPK}D;JiYc_XI9r!S`Gy#2v;dUQU;d"
    "{{xTkL!1tVdc`>HPi3<fi}MsUcU-~IO>%ISc*x(APxXZ%7fAM>_ml|i_f6$Z#M}5icp-L5y(_mVR+;>htVkYXhetj}&-p>(M|z(2n@N+VfDgn^!bZ~x_C8A2"
    "y+)bQr$TGTBVwdyhwr9wHY}trb(WwwIEG(EwKA7Pzp!7;x0o*MIrdkcVPo+bsu<j1+9{vZ_Y{8;*Wz$6hv`Z|-8X%J?a2)`?_jg6McH<7VaBr(Tj>yJ1e!3V"
    "eWk!DO8~r&O*Ty-yE4v9k!T$A8*T7x^F8MWMB7Y@083V|)T15d$_(c#fm;bt<PM^np$$7aqosS1D+l!Deufcbkg3L2q$<EBAX7S^)REd5SI|9N?JS|bVM9-N"
    "nCzj8CqEI_**~~h%mDO89H;FGp2bt8r;y^mkrhK-MIYaOm<Jn$KJPnw%kkLO7Dd56xi>a-%uh9S)vZGtiJ~xy9h*Mb{{v14`;pcD@AKQlK+>S&P&Q05t>ICi"
    "YyS03qXNa)fiN|c*DDOAl6&#~^_Puzz<S2VT+8@CN^$|QFW}F+ue_9^nCc<6=BufWes}r`&mn0wQCsTiy-P)Ic<ZytJ@G{TSyma~A)3)ka%xhaGw1Ln^b&c<"
    "U&6A9P6qGTbKth|5;1478LlMakbxFsFB3KRwQ;p!eR`76M)FWjp3hFpUWu++VkMow595t0Ngbin>DtUaYiSare9{HFa4XVpd&=M>i_`ZYy9!E!iC~;*p|mve"
    "t#gFsQ3y+IusO{8Gy8FRu@}1*IAc@L3vyA#yW%o@ki<d~Tov;IrXZHn7{tC^^GZyPS&8TRn#hw0PCjd@Zdtzi9q12E@XKIV+i*19)(u7w<IJy=1)j0;ynj^!"
    "d|2i*hxwT>nivR=(N7&C9VP8$9MzaJ{!YOP1>HBD-x9ewzu<6Qxx7+RESPL?*)q@%y!Jn_sG)6vqa1sbDFipjZGx-v;HF<T4cc6$V6GOUL08+1BXAf~#Sv}q"
    "VEY{vqMQ+Wu}2_9uBVj?{O<Y9{U~&Yq>uu4S;x@RU@1p6>J@wp3Hb(DLb8(!EJcJ|vLAEBHv`nbPxXya5(?>eWCQ*F<vVrT=}NSg^9#I%s)NPUMA(-uZfZb1"
    "VY-BRzn!o#nvBZPv~CJ0;vWJliVxrp_$157d~mU*NyIs#G`K*oB^9)FRn78yiTSuTe=xQ!yWhFT>V>O3g~cb}LVQ<D8t#U&WSw+NzeA`9?J}0yWtEctWC9_b"
    "V3D^pEPyjSHe(a&DcFenFf6VaQ#4eW%Sovq-BSj&Mt-!^++fXym~z>p*vWBi-F>AkmJ)&0Vl|>4&ZiG~Zu2#Bn%Vln=dca2i`mHcWtz)7#8ymGvaZq&_t0u-"
    "vh<KBAa=9wxCxF}YddR!bq>`P*ikREkFlU1awqJcSh=t;2XbfXz^k;{^Gc;2GLIErdtW==Ix2IMxpelJaewIPA3~U@G~OeyH1O=>Z-5e}*&v)d$mMdwxWjyJ"
    "e~xiP>EA3mDx^^w_A`_}Ti7F>qkmFdVu0-eZ*wIxedZOhzqn-jFv!9CC|yiS%vm9w*bgqt50vq8bx;egAl5TpF;4mFmF0doJTBFB6i;Cg_#}l<{fKVzH7QYA"
    "%m~yzs+ahHc<K)|n)sXkrqd^SlvnaX`T(vD+IfnT3x%^pII4>~(yT0-4q=-#Q98?4<LzqkjAO(KdIgw7_w?qPJD{DQv^$E4#;4&-dK5l^D}gK2DF1t@ANho+"
    ";pqa;!4IGx3ni1M4JFZ@iuVbL=qneoOu(`_-)|DOi(};s=H|RR>{i>G5Z8B|KTnP2^+p#l+%pqA^&b`2V*?=ycgaXvwYB4ZL0R-Tz6zjRr|B%Xkf};kVgB0p"
    "{DWHbU+-!&<JdRgjj&4Esw0)(;8^aeqo?hzqY77x*}+Al`Je+DNgbnOLAZ4#Ia0YRZIO%e$1)n(vqLe=&v^+~>5J&v!rdXZe>A<(f88`q8Dc0WoxzKRQe<&Z"
    "J##TEM5M^k#5pqCT#{^Uu(*3FAI0KyxIE2rif*LD`Fo)W#shJwo)h{?m~fRLV}(X4aBUIo;tA_-mBQsD{LDMq+n{uK=y$wEoX_l*dCpmi!s(N;)@DV5M#{Wc"
    "LLSU7BTEWdj1P>5?c|byAa0~ple5HrWMRV-PY$F!=cK(>zv(8u0fd7Fwm+DIN{qS$?^O!$HUBDCPx>$uOKp>%kd<&h;ZN)DOb6Q|$M5FC!qVVXwJ1KQ6xE`Z"
    "?KkP@RKq;M$`6j5$loT;yDp(5$5{AUs}v{_9G*KgcTS+3vUF8nVY`|ue+cOYKL_m6GFK-sGVut_YW?$G<;CX@2wn{`>axIpz}Y|SC#d6;f?yprE_g5aQk$oC"
    "M%AkhuszoH1`p;X=YG#S5Xe<J2RayDlMdr>{%g)Rb(;{Y9iVR5>bihZJfzuO3OMjop)lBKZbn=nThWK<qOPBqKHfAX&in~Y0~~Ks_Q+?=h2>xAY4l>o8gddC"
    "*Y|=m$+B_92wFYnH?z(C9b*P*m4prQHmMMO+{}2J8AdbFaI-K5l=2Q2&cu}!GR%A2gxs4ytR3{7mwRP(pk~mt_Yb;1Jtui1Glp}~N!E4V-Q+6#EKniv9YdiD"
    "wHX%WCx|?=(bE#GfehUfo}gEttG4=%UDlsvmy)bhl@4ji<TG#g94DLNw!(>MfUN;n2#VZobdQrkbKlS63tUWz*V3eDY6*OfFN13|pm!h&%?Wu(q8xJ)ud_k1"
    "Lf#Fvv-U)(E$&b}LOXH{DC@7z)pcas>)0|A>Q{MNEtt5?fnk4BVe>X2PMe?&$A3WwVSm#e{(Wtg^#Q2QPefZ`Nv?#wR^suh4XWQuv?mOv4#_uhH@sA-sa6zE"
    "F>#;?y@u$hbQbI6meigFEs7;?Rw#->-s3=gFkBg;eNmRvKZm;eA-E1aFE`cJYtI8dTsF6JFh00nIi__}$eii)RQIX4YhV<-=WB@v^T)kdJs$WapbH+&Jsr3f"
    "Y{Fj?^F0`U1*MT2%{4W%R)fD%u{lMRB6v+;R7iW7qGo6_g$QB>GoI=}9@RE#VXlX2ceS^g>`T-4=Yxz6R3$lKSNv#SAuXUxkW!Ut!4!TYE+#%ux&;ObGlkPs"
    "v_S$3<e_WbPAR7uwOemf$IFw0Q<Xx2cUlp3Lm(k|KA7$s1%83Nq${6EOd_gSu+UY#6MrVJM()!<^V}uD>iHA$iWL+N5f-Oy*O<EgLzX0i+xa$q6gikDHa5)N"
    "6TBTv%Z<o?oZq8hO|XM^PeM{cVcQB@7^*~2UNZJR{zrGu-`oldGAb*Lat5v)M?~8PaXS;*ChDb&!N(h0<d4W}6)Y2MsKo`w<R1xPs(A5FYk#&u{9y2k>1ywe"
    "_9^XikLHfgi&d*>Z?!Zv5PX@VH+KRLjV~<W#IB4a^pk_(hQsdu>iB~;ANSHedTw|o1yYFGl^3b**ym({yLQYpXt33@4`wC0xNjs;T3jJjr1C5~1(&{;@X>Ad"
    "y_f4aMawO+6tx$9=Pv8^(}lAO#gCOH;VF0>)+ufnF9e14d^oigGt73xz_&~S-05GRQ<5#gY>eGaROA|X_PZ*{iOPJwq_L{|SC5;0V;@R(&6*EtGPi{(nTsed"
    "*MV8CY%Lp9YK1!6G<Ba?nn&Czt|ga1=YVeJ_xcV@V-DL(+0JNg<&;)iX{K}v^a{Si)zC6W^Mq|&K6*v_*%Z5M|Hut-EDSc3`vq?2A1-ijYP5;l+-GCEV1<Na"
    "`$flt(CgQPw+XkZEU)sn)hGFHF$--;iQB5QPHdUD)^Xoq;yycOIzB07Hsx<h-c+$*UEXJWKsao)Sz0>|+TJ-@IOe0ToW*tr&2@a|^yt1aKd{i(UY;xbB&_hf"
    "0UXyERj`@CY}yjKvoEl=y{-Kkx1SiJ)uec3W`$zP3bkBLOL95`(4vr6?KO1@4K}y5l|#+ABHmr#lHX6gGd9YM_Ay#fuoX0OS4WqeZHXRWJn80og|y_)unw#e"
    "n@i2{Xnr>puG07;$%7m|pDL4e((E=F;?9ewXxaFItprPD)8+e`GMFzppImRqjlwAZOlAwe!u<}qiJHtZkz-a6+g+s$H3fhQsM*2}#sNoBr<uCUeI}gMG3~8a"
    "<LeO#hRIBM>K0won-m?+z9335YxrrIR^o=KJ#)@<g&F6LrsW)#8RUD(pZ0s{;^ce+nD3wxoDYs>3#{ei|D+aE=f!p60;UrfN47(S>4On1U7gWP_8;rpkD6ZC"
    "66!kH4K*Piu=PMsn~Y|2A*IV>fyKFxa3#YyOQ4~iN+Is^ELl^ShYHv-wk6y+E*-8W%d>acB1}alm8rll_5EZ`VuP@r(81D|GBeFM5=Db0>^pL@VJ5mqH)9&G"
    "-^n=UbEYrkc&NdiMI*BF&_-mmltFf57Bd|7^-q8sbpdu28wD(E3>b-ek^Ld2!ogx<0ofE?VrWwb{&#ps>}jruCo_APo<e8oIR4r6tGL=b*h7%#+-2c=;iUcz"
    "v&}n}UCwl|tcP=bM&bz}fqbcjBnuN|ihL?gjQ+!mEi33SzMZiVvCi{`ss_djUEm+&`jG$Sz2SB0F`j4Z!CYyi7>#Cvy~J?V2x37o=5gjnFc2RR2U@d@B-4(#"
    "7SdNrvQMp1;1!z0Ek!x_fiS|?Na$gSH;(s#^pV6z_7nS>m}GbZo`QumCRc@ei*ad#$TV1r+Nb-$E%zT7I)ivaUa9|sdTJTV?d3kAmm&YuFP4!kwlyIr)<BHr"
    "ue+8Q4y-u~8|#xjR_-u-YpY~GkK(OkV+n2|+Kv``i(Bt8G~E(J!UO3Y`QM$*nLnxOp-)=PWus|m2$PL;=4P>dP2KsH%v>)|3^9!-{6%T1wTq@xxW{Wx!lSU3"
    "7s9i!88eG;!)dx-ErrNV;xl8Gry(NPBIGtYib?gJr<*gUsZ`TPP@0-4@1z&VtFvF3u<)B=SE^ws&cqyfJ97v<RSqZ9s7JWHXFvH=sw{WU$ulNM3!EF3OKQ5S"
    "vFC}f$U0j0oR}!hU%k?q9LoRF^j3bYQe2-cG*BwyNTnISMNvGVuF85gCrjKbb`~RzQ!Rsxk#dH-PKeTG%hi==JYRclI70Sf3pfLMC@mJ-k&}e}%!~NThHiPH"
    "`Z)L~7^yW5UcisA1kO9=qHwfXZpT+}-P2j<n*LYT9~8TP?1sXUX9nI&-OL@7OicPec>vSdcFXY))br#i<MDl62k{QMRKMHQN7)|5`{we!;=cN>Ly{V2e`eF8"
    "gYdES1*ulNn~roMxrVOFKajqMR)^G3Z+(+Kz$G{;+3s^^k<)*R$?!bjX=io)G1DHeBd(acqPwFyQ-13mOBF(jqbgg?G6)>udGZk^t^26$VjX{Rxkpx>!K*HD"
    "PqLnazn~M`R<<_u<h04j_w2%b_?x~c=OHOoJ4YbCY+Ng?a-d4)9<`^hg08o}3Qw3%(kXtsJW{G=Dko$A2(?|{f_PSIntM&{qx!{}#1bMObJAk}ZrmL^2}#>e"
    "rAiT6TaDMs2dd=J+7xd;aNYY@JPXF)j-ZNZwXvqNr*)%NEcieR;2pVz@?F7(dBxQF-n!(`xMkL!bPs8w`#zt-^cQvqmTJ3#fk1+qsFDDonzjiECGBTXHR>nV"
    "H2Euk&>AJC5I->4e|I<j*MGhRpU7QRXP{jAC!S_k*$#4J5{KDJgGrz-ya4xklj(5fXYJ46k)U7xj$24S;Z#r(TA1FpTqX)HlSbnu;B6d|1LPxbL*;^SRZ@s*"
    "@q6@_yr;oo;tksrxul;g53{DiQoa&&xPe5&LyY`$xxDj+r(We;fZ#*0AMT1<08@eFzwF;;Sm2GLqoV}1eIQ$!EEnT5D%8k+>ou855<ejWGdZ?!$Sd8~!pDz}"
    "U+B3m6*KI@gLs=#M=T$5rgTz@O9pw9Za|!!bj!2-J8{FDp!=A5z|Zlo6?cdO>95&CeE1}}iab)@A$5@&D|h@k(rMYM`ju;P7pbl;Ja9*~2{D1F+)YY!;H0uB"
    "CqLv?9qEzPvqCa2DxK9>wUw3^7_KhYCIyxS`Y3^rb4Zr`Lbld1a9KRV|LF^o&-w0^?81BHuAzsihj74q-X>EJv}J?D29PZ*)7_`$F#o}W^@DG2C7*1~u&l_~"
    "=pBOFun-!VV_ZISH{|Q3;9~w5m_X)Gd%=6LbYQ7E8=nr03w%*p@ulU9-g}ClKPgP`_EhG3x~h>{X<-3Y`6NpNK0KHq$6%eIWUz&2m)2CW>nr2^;_Hf(+(fM{"
    "N2&Xb$>NNhUdmLw$UEOuMLnw2adi=Tr#}!MOY@~g{Ad3w?Xa)0A`8c}>nkNZS0d|3e`+@TC<5~>EDfc8>O@~P?Dw|R3Tqx~FXJ^jAFuRPUDp+N@SV^fr$?@x"
    "h7YbxhMUPru%rLgdfHH(iZ+i7DN0bxHR$F0xP`bxMmd$Us!{nujysyFM5b%~%vHrNpolxj<WTo~=Pg}bjRP;G5}-aAizIfj*cINxYu2t7$A^4Oh0Jdmih0IO"
    "fu&`JA7f~RHp8tT8KoMl>z3mRyvg^GX>4n5FJs?brDY;pWk%Iz)yh=sP_<E&X9=kZqq)^=a~op*0V5>;T_tLYk40Hw5AfN3%(1HK`YL}`tyt}J)vr~1S6y7?"
    "lw%W@L3QI+z;EhZ3oQ+kztSh+6Z<=M6gk$u%(lQmJEpQT(Qe|B@PxRgHIvu6hRIiOmzdVX5j2Zw!L|k|(2dG-GvRSPV2XGLd6`&3d1^Z0IuzdvPl2udN2P5H"
    "#gAcgp#ob{>!{(T3HYit))ggP*H`w{<-O8j|7@(!*-Cd}AwKSJfU3r?F&Co7ll602h{NM5M2#ZL$g}a!%qKC#!mu6CC9vE|(J5fP;jHu>Y$tw(`=o>ZcK8oH"
    "%VdxuJCU8^d5IE<_3(-1;o7UP6izg4i=1QH>skp(eK`;WG^)(>@(hW(<W_K5Sz4)QWN8;!g8v4G!#ea5I1cZ{m4&yKOeUVa#4d%`g<?>WFH7UVV;D=_w$wDc"
    "sngy9Hkn=Ey$5zV`(-!fj-sB>FEr)-5@bFyIUt+n$ba-}hy76T!YWyo8;-Je;Ly`dW1diF>3X2)Os3Do%w;&~C9De8#g->dk_1_s>C5i4<}pnrKI^e?n;VRp"
    "=&lR#uHL=~Urjtt7|b5`|3n2t)|AtP8<aB73~`zF*}@_H$n7r0=6jP&8GHv=MLf+Xnve4!E(;!)@8Ny;8GDim6shW;#Wp~zeeFr;xk3*W_JZ-u5$ddWrLF~e"
    "P3-A&NNbVP&;msgC8LYLMLL8_#!eAF^Cg59^jD%z;SO++xskUkq%EaQbC_PtTD*{1&rB3&<HF*xa$odQ$%kY#RYvH6-h`NdY&zgivAhx{vHfvhM#n0?HaHqy"
    "<j07u-K$w$c6G})OF1+rRDq|b6&3bSPHGDbm!F6;VE`;=<{4+BMsQK2nrVdN!3>Lo&ms%JA-0hFwO`MF_4h=_sQo0(b>=Rv+6qLrKPt)ghta-HM7FO$oQWzi"
    "ZHaB6SpLl&7xrT>^sloAC^h7BI)WraErhU<K20UUy0&-pGa!<S=p<T?+Q4LP4|r`cgQU{q_}jk4d<kh#i2aMs+{%20XP9`xYbnoQ;ZM34d;zYRA}Xz*E)X^K"
    "g+pGOVV0_#L_7!WQF&)mSjdv&nMW>x6=;{Z623QYhEdFV&m!go@s6gbUE~>Js@R*j&U__n;@{0Z+}$m=<p$=3(x(t(eU?ci2cj&pcWNo-0Qp=f5BG<j#BT2C"
    "a&uTlsv2`#X22QhENe#Tz9Q^o=@hS0?Zkn^bn61k1^+Fen0_T}vAxBqz7-6^{{$|3pSl3GB>p}b2742g&~3BCTs7yF+h^T|-+(G?m|L^fw8g{U&2hSwp^2nr"
    "tj=4A{zMNEt~=v>IrI$jvacS$)X<EX;5dQW096PB9}IV45bkA%(-)`+ayfiK4>T^toy8!!f#xT4W`89cO66m>lOZk2v>&BXf9q6#M05XjtQ2y#G^ZxAZ+v82"
    "VY!<&UZ3KqXft3+-e&zIj3IRHE8s5Kn5qmSsHIXa*bAO3+o-zo3Dk+$nNkyb$hW$tv4t!zpdQuAtjBNjCVK{o*L(~3_WE(uXB6dr?6GCP60TSp@sU(*V!Q8?"
    "rz|*E$%L<g;{H7SZg3t%WL82e%MB#H(Z{GJFwUFAOku8zFI<zDBB31klYT*3$z|+3h|wFD-aFE|7+LwYa3=Vy6XghEhxKztd9nrgE>sc6=wiue(=gDM4@XI<"
    "ZG?eYO>hmlF|pgXP)wz!z&X~N-rlfQW~A|jwF2=JJtn$|E3<#5y<mB00t$Ernzu@0!2#V;<`tC5W?(jaXPpTgD9s}g+2ERU6-XdAdFuI!fRWY=z6fe&yJx%0"
    "#MtVAVdQY`rqRy5MA_b{%tJ#X^8zrGi8T$gRk1JRN+%vlEO4~tirVIIR{JD`Y$jG<e^_<?=EM5$<5o5T^vT}J{zg~Unb_iN2DdbExTCy1hb;szvkRgLZakR6"
    "&k(DCe)JZ2U))Z<gKfcDeJ!yq^Bb8>9-_~Hi-t>~UcVl>Q|!mYc~-L#-saZE&dI!)7vNLkq3JX~$hndkV0`C#wIJL0vpAYstN)d$CZF;bqV~~+g&=)VFbXAL"
    "5^>5u*!mM&o$913>fR|91%H}fc*_#CL1F5ibrx?Tms>W0g}U(!zdX!zFs-LE%YPH+;^Us-hW+@MX-Lj#>ruWE`KQ`FJ53!E_XL;0w}@ZKCE|2>n|TACk0&Xo"
    ">C5~nA69n9R?w2Ag+h90{wd(?Ow4k|QeUKr#1p<Q|1HN!H5Z>r&*f`Mtg)k12KP*_<$NuCB9qKP=Sw^b+vqAeCheUh@O}Alrh%eOvWAp~`nvD(2`N)C`o<}b"
    "s6$c%d6D~He(Cd;RBv4=Gj#`k?b!s5h*O9gpjrsa{|y}^|3j?8-iZc0P^QEkp{c(z#1!l$|CC4I4tkRKom@{xD>tc&;%j;kmE!lAy6MJQ&yjD+%*OBe9zrE8"
    ")fFG|Iz9rG4VB>64I`;Y%LL`29L`&;bNHYz)l!3UWu#=MnyY3Sl~PI<Ia0m`Jg)jmT*hYae*9i>#?<k#c!E4b8ccUo8j98VYw)<PC%EOh<1v{R;E$GdwAbh("
    "QkAy!b9uVCXjF_l!r)O{@Uc4zKFwSy#uB&vTjg6hmqXr}r^+P%Zuu2|N@=b37e0E<5G!#C)mAN<Q%ik8BRt63+4Dx)C@#buEj&>ij1wzK7w{;)k#oP08}i}B"
    "@mLuw&hTwe>v+C92Z~?CaAB#did<KyVSON8^qp4AsI|pbI2OzoBh}5+AmujUmcIM<X<NynLQ}b!GAL`X8X)(W2U73p!txejDj7vuKxKJ8|0*<7wOOf3hD<Z&"
    "HuRs$*0?Bnf%S*z{5XC0@AnDjxHXHZS>DP@1*I-X$IsQJmI~Sn%XKnIh$icRw#pW1<jRS03+3`kC)h>OsYA>$axZ)t=TW`Ov;cN#0{xSGf?AMaaf$Q}=OJ;6"
    "^frFCP=YwElu!yND_*RYqnq$ED>}d?B20Ow?+z0EsZ=^(Eq<jMs6%hlwek;@kLsd@Y#6E3wOCgdNeM}2y7ua$tZniVozvgV)yHbWSxQ|T4KBzZsb)f}jBp}V"
    "h>>fArZ7H%N7g)I44eTkn>w-tXbeoS8ahT7(?4QbvJ0e_NZXJ>S7tLpPrx(sli#XqE|y^`gjkyGpaIt!74@`W!bpm}XzfiiLTTZO_?!6M_X}Y%4+H~Hgl!_%"
    "jolKO4K3?Tq;`St;#Szfdj<?39|!}8(s&-uU_uHSy_V>T%8+OD$TfzI-~y~kGF#4ACYa}%J82gJ#c;BH0V)epg?u*A)P{|V&qNN}Ke*%mp+jnc7l7+Rbs(f~"
    "hts{)g{xWFv^~&J&Q@Q$yX3TtpAy2S73fk*ak{OL2usBdBWj@b^jUd^#^w67w}w_B1v^%{4yUnyfRdihQW12Y`UYqyb1n3v!Ef@dsPXCop@ESzB@xBVbE$j&"
    "QC38qW~+w{A}Ug0u!3>1u3h;L*ycGR@CuXGH1oVzMS1~z`gK%K@*CZd9%K7T%mTOd)4e)VdwM?DCC(Q#G8=s3zZ(p^J@$cngP3HRP9(xrA+;`&s|$K?&FN|2"
    "HG2(w;fu3fiHgRa89Eq4bO(a@JDShzfGfyl8<ul><Gy(YgC?f0{2Vp`yph&YE3L!u_n0oiyh4ZRb3}o&onfVUIz@+iouzE~5H1}GVpSuquhw<91q0{?Oct|>"
    "Se;o4Inie`WFkW-IOMkUJ)+CTPS8rL^~sfB5~@zs3SqHyThQJJUE!?glzj<&z!2aH`Uh<Nqy7*&8|&;wJhfi6mL#gtb5JD|<*0;0O_g~udyqH)+K0Z)9$|}l"
    "mF{WwGkT|3j2exI>=&?z=H?5@U##n$?M+Vp671|PCw209sO5qV|E^mB-@rup2yXUHjo+hvq9az01#tu+mjvm;DSV!CSmt;gCIh#~&<-VnmpI0mu66dc@qVU<"
    "_%<kabNWD8Siu|sP9g=Y<`P0Pq;r`+$Xob0j)&zyas64iPdGuW7EZ%Q%Uk<LiuDX7gp+u8;D#(KS8xZW1J@I!66Zh_|7!iofYJ9oRJY`cy<%#pbyX##m4xNo"
    "Fx{h@Sf((=v!=Kkx-Scxas>bE@<)Z$pegfEu{%3!LB*~$P}+;W5VMj&Bry?|>Y$3k5fhcIpq;fcK5JmK8o|xlq1-8fiZS1aYWDGTD!`!*HY{*dTWgrR&WeUH"
    "hxiY2rNF^lA-D_FW^OV~Lj1Xpz8dnO4%OP_{i6fxM}9kOh3M0=q(Zz$z8b8byHK2H%XYNn`Wt8R(P(fbo%lsR5nh!$;L+*|x;0f)EuBl|t;bowO}z)b(N5|%"
    "dPGEVQ^;@3aWGJ>ORrLzDs{8efHAmIETp$e&52#aPUZ_Y*s7vjw7D$l+pB%cdLJ9*Z|yG?(#x`Zl6q6Rz}GX|xj*1x)=RtujfwqAL}&)wC>J-MQ#ytm>y)%l"
    "&5{2gOR*uZ19uCCGlH;7Ki4Uk?i1Hc3e`Yapv~vIy3crK3%f&e6HmEMArE#Hwu&nfE|N;{SLOY>vhu8ucg~IbnYU)&R=@fE@ejyo_Bq&wB8Y0#RNqi?Dsdww"
    "Lzhf0^L5tRsr!SEwb{PuF<;RWy0h(U$Y+{BnRQh|jBXN9lS(RIG_WK<=Qhu8oxe8F+tAfe%Cy9`1C+qKr7+)Z{u!~xJI}m>DXZ+kJAw@ZU4&*_l)b(q*7k+V"
    "HE-~Il#>E~<F)_p%nBWUcW(Dz)GOA?%CDv)LI>vz2Xr(?Pq_Q`WZP_59~@@03=fHc?jG7BwY*v>FeI1M9Kn6w__%&-9eQ9$C#o9imn~cllf=KuQN^-6kDb~&"
    "wJWB4-|$<0Jz;^QqnbU!mST$sX7)*@vT9wRNifNC7XKFLB(~HRc`Za~b_E(`KL9@=9x-SEoCrI~gQeoyNqo_ph4%;@`2%Xe^hDp3S&hou8{3MZNilA6lBFpe"
    "?e3$R%)iU&Ml;aEBxG>xiJ7GH#@7*>C|9V25Wkb@8X!h{J6a=ze(D?IDnEx`VC`?4Xug`E6Q*e+4RmC29)oSVnc2gMJ-D*pjep{!q$Z}%z~UHgToy0|TWMFN"
    "y-N;*&O#;{4t`Ubsui`4@-eMXZbNxrNa?<zwaQ}yCACv(mhy=%q?>Gbf{xI2eMQ8@{4b$tgC&8Rbfc=~ye|bC^Ny>m!m|_D3*Z?0H?83x(RUhpMgw*sv}DfA"
    "^%P_jw3qBvn>y-NKA~~ukG}cDAnrW%0X-0>Qqw>_Jj35rd*V-lr07eIVGahgvNR9<Qu6#osGYD1?97pbtJH9iOAj*p%<G85WPOLu_8p0AcZ-8*iGLxd!9=ol"
    "NQWzmWw3*G!hX~ex;GqXmvX9$OTk{YjPE0r?Y~ZZFgFV^-2r(pmFoWpzY#ZMH=qvog}xnRYqA&qm_?{t`JJi@LgrUk-ZGJA!2?hL(+CSP5(hnt>1Rw?^95n1"
    ";sv$Dx}*l<r7zfwmsyKSjf5iNMPnUyjH?NMLfjCy-BQ_8m8$C+Ng7-S;2!4&lOO+XkgPpIlZoZ63~^nm9eLkU*m^0h2fc{BLYCz=MF%6d)BW*6xf*uyZ%kqI"
    "CwxfUt2Og?&sqrXumiyp7{xV17Uo}wrEiE4ImpI3x+hjL>hlc2LcRg?Z|tm)BXXVNFPJU)Kh1+%K?U|LQx^1;B-}A~6aD}fSB*@}w~ge&?K46OZ=~(0!{As="
    "*9DU9xn}}(Ug;-&#NDOgwnNC88pn-5V{BExG@=F9-QGkfjDPpd0<io++?j77%x8aw9YWI{M_>i;f(<jQvTQ@Gsl~Ck=>u}SuC%dT&QHt>@F*so`U<|r?PtW)"
    "G5%9<F8oRSjc7v{iQ>e4Dv7t!&Cxht+tB)c$IzTb^Cwn57;+j%%M)OVkVBM}SlAIGeA0{X2xc;I96#jelKq+e#5B~!5)oPvZ{iqvr99ud5Y~_$xE9c@!BS$3"
    ">mwPOaNrzpGE<h^%x)0ZdLp!lsN$kdnIiWx$AX&F`*=xP&&JtmqN(Om`YHZ2iet7?Q=|-`rP<HFv_vse=|x~6ep>OfRdGyk@L&r&foces!*H<&9)TZ&ZsO1w"
    "Y+G)tgNC|e^L(g9!r?^9z7HKj#h3>IA^$LM_oHX--%;xa45E&)8V1qv_LsIbc7|CKTu@;gC=T6ZWsZV_aRs~-FNcFcX>bvi1=qQb%woF&rzpXk)b-_w3giIZ"
    "WG)SgnEUuBtAv;GO+*G^e_?Jqw=ZL_I$a;GVEJxV|BN|2i1(07%x|nm;MSbCWHq`IXhlv%2gH0OOq=AYsqo}dd6eNCm<6V;UqrSc&q4>;)c=7U=5N5(%I@je"
    "<+EDalga8nqP=)uzKZqPBeQR4CA?3flGRgjg2)-i@DIQeDU<1I9t7>6omi1y;yxihP%p<;moH+Y^{wZ=r8J257b4v36>t>QXJS|rQwi{<@sUS`HP|ZJ<XnF^"
    "37k#%3`?u{sE})}D0?h4g|yjc!bw7yq!$e0L-D(E!<Pchptx}*y^a~q&2mh091J0~Eg+fLANf)HRc#{_;A6ZeV`WSSRGd8(^0>#KZi&ksV{Or}zo$}aoYF@5"
    "57Uu9poLm;H|r*aVUuAe`#IY(+dM`Qvxz%gPxcFH`v2NE@3$zfE{=;Lb_64cz%J~%W%}HiU6iQUVnIPev0}sCqDBGhYl)&JF|lGn5!gPn(`R=<Y_G8w#F9K3"
    ">+>41p(ctoiN<$+kAK6x&pqd!^Z9<5M#FwSR$RcwaWJ#oU6Wjfp2nM@XYsy<_w4h1?JNjZj5L}PA=xvMX<MA(eqtT&8ilMv7%ah36u%hi;As!{bTTf|0NBp{"
    "7N(FZl_~MWS)WyO(`e%Fps<8P&cKcW_C7P+{gY!+*>mOr3o*xA^mD^d$n1lwOht|q=n>kp{CaGoKMT6eu45o~Iy=l0>Cd#Z<-3>%`PxAU7N)C&#=t${STlx3"
    "I67>;#P)U%@rIlFcd?+0p|(kHDq+*PJ<F{Y^NHBcp(o}Yy6cW?{vy+kJFCsBfv1`7{oV%4Qv=LiZM^_}U~RiQ4xNK!A_LfTzk%s!Xl9~)vk?JxI*&6;O%eJi"
    "?qc#4XuEX^WHaruhI@0giW%Vp$;C*4snl`@TU;JYYT&jBOWeuAQ*Tz%l*%4Ntzo*x5G`WQFb&32$RJa5=o9mVPmuLbk}tw%T&)p9`FMN<)(3{s6X0WVZ@!f>"
    "O?vK!`Ez_fc35<w=HEb(<H&nU4Y>=CCyFpLz8LwMKjt~Zx93XYSMomQCVLLK=LS(T_YA{oa1m?7^N25@<>tZY69?!2Xv8e3W?<d!?Bl6pVytCJJFvIfMC$=!"
    ")wXz%rGL51`ed)0{lhfL%_o1h^BczKZq6JxeUCZ}DtsG_gU7=e+jBa*49&4pt&=uG`AE2Vy<@s-46LGiu~Bi2@QC<XjMrbrRGB(-xy}st(9zKepBd`erwnaM"
    "GCXlKIRCav7`3;-Ypl!>#&TP=jMpW@3FdL^T`fm2#dONQkh!zP1fR6(u>$><+Y*IKoZeOH#@Hz4Mkk83`+<A8Fx%(hT;|{5*Vu2yC+4Ttv07U4u6v?qoNt!#"
    "SK~(ZE|bYmkPrF4V^;`$xtkR&@Ev45@e7EAC%}JVd$IVWA?}yXJWr>}Prh&eN<xel3b`!zCQ~(e2>b?K(wFFRdo59boKB+M&xGkht_)<S@|G)QH+p+%Mv(qg"
    "8{#EcL-d6A!bXR~?_;9nNdBXkE0u`PywwR2$XtZLqkt33!rKtbEU8^II!x=QQ_I`&3q@93!yWcMV=loPw!BSRPb?xIVEK3ps068Z6*EJ1U;ACmJT{Su;RNq7"
    "&f<G&jlrVvY}9E@K>sj16Wu!6JHnmEHD%HTuWtbRRk@p;z2|Xdf(JktAM2eX_~cD;s?g3e1MPz0&{tYL9fBqr$`e;RWy?U%yoxF8PHwm~Pt2EAGdeg71^AC("
    "h2;e9(M>Ynbl+oh7|qO)7}4P#`vadZHI;996Af*M8^k2SK=whVLCv{XON8?ZH?Yj(?#L~0G?hLoO~kJ5nb2O6#Rza(>q_g0JWJ5@mpR5rnlB@7_2rIha(ytD"
    "%d&m|<<wQMfXD@Vu_M?gtug<ieim6{@jZlQ%m7DemcB=h;&uiRIh#|ho6Ip#=T5&fP2pQiMv@-Bg2`wmjFXRuzws2YLR~JUbGfb>Xa;+;yod#SzW*bZfiFV`"
    ";x%vxerWmDvYR;}Zjd&x_1rX9G3<5z$*tlO*hQ9&@!|MVZIkvMOK09C?{{LNb{c|{kF;L*_w)9*7PECsU)^Xp+uRi8aAU_HJl_Y4$Az`hWafqcKmM8AxXRXi"
    "d|Z~p$u6<vF*XD1x@4^8WzEo0B%I>baZ$;fwH=&GwAcFli-hD&VCPy6ChB4YeKeOYo)YrpM&^UFyRX)2z_W=Ayo5|3blw@sF}_r1wN`f}rn6ioJ>ie?Y5dRT"
    "8~7s9gFC1?d?C>UKBPze13Qo4BBV@Vkg!zQuK*#}H+R<q_!}}4Am9+#O+C~SvJ&JlH~Mjr6w{Ra;JMJ=04r{_+$8@75%w(mJliV!ClX$tNQIA}8t7-BfyxF$"
    "z@aYNJw<Ah>b0Sj$_OQaPvUO5_4sOR4b~T6peOi;JcwnQviGgi4U#`o-iqNuCQnQE{S90#<6_!DUSb>35*rGZS-N9E<9?q>JR+6w)#6)z1$WP%Q@K`ujCC33"
    "5Py+RHB(F`vJ@+`Rx={MNbJoAI80d0JZ4f&W0{jobqs_Xh&b|!bqJoJ?b|MRM)N6Rov=evgflLuugJa5^`RolFL+zab;@MJ0pYCj+A@_oY`Y+gDw}GI5_@2;"
    "tJ6%;!W(}V>tzCm2Z^u5LVJ7p6**EFY-<JS@d5UU>LcYSR;WIp9QrGAEAE|?k8A}YTXA3nc}GdosEBoed1|*nv40B|rT!|$$%pY3!I$!J_FF|HZ>wR_V(};D"
    "y!<OJs)~F;XcL^H&L{5EmrB#Q!=aYuqENkRpjkwJ;FN_|YK1Q19eO_d8cYq&_a)o9F$GnrjyPr^Sy8o1en8~26~WCyFVGuIK?~IqG&}W-Tw!mD<jQ9>U(+J*"
    "T4pNsGnpE^tIjdrRF)VZ`*M659f5A5-he`^9;;Pc)P{uq^hl|ta*?#jSC|U>TwQ+Ps<MJVCeN~mlb7+$<St^hI@#XKQ4qCR>=6fppXk|Op?E@=3I?ln=z4ym"
    "+u<2zAIrp(7wFSeJzgkg@T2WRs1)_S+>?xxb>#=y@j{fegWjRevNcsc$Z3H*;XA1jZm(#>7dT|^9!L;7^8@I%;z}DwcMt5A&s6zrrE0y}OsMA0W8u^uFb}^-"
    ")hdGnAlS#T#U2f}<*ri2!hfYfSS>$-8DubeT2(X?3$T9B0_rFr_zyO!dKRMuKUXs~&N+QQW=o^Oy3)J?K}4?Du)m5QNFm7U{j;bg!XY7<hpGPDCdG@u%4GU6"
    "VPcoj7?mQIlP_$k{9jZmeI&^a4~5nt6w#iJRG$jl<n7YDpdvOPY2LZ$hpIO_V~D$S1X+l;26a>c_QGb6YVhIeKJuj6%^acD@P)!1v4_+-n5+G9V~7mit}y(0"
    "WrFt=c&|RgXM%K4F1z`@U`(J1RqWTPCG-pF2c^4m+}V|`rDFrDZ8M06AQFVxx>_e8h#chh6Xn!DbQrsv>Q-R@bV~2gj}<RN)3jS<=<4O0*Ypa#bj*fY?6FuM"
    "3Y!s!*b~Z@&j!og%lSTtO_+iAPpPwQHfDt)gx|z}#4qF^NDPh=4^#I8m)*C}5@m~onBL2`sPVLkTma7yI)Nm&7n)Dngx2;W;49+3K2qrrD5CmO5HTVUK|^8|"
    "eFQY1$3j->fOH#4vJbVz;)8>yVKYBnIf&op2Z3}2^=WLqeH?a;j!8*V!|6ZvwY9BDo&^%CuFFRSHh2+C<R4X|)F~+(L{bp*Tv?{nSUvtakV9_`v20o(44zC+"
    ";hR&Fh+=-dy$%{qy8<_uWjmT7<r>!>qIyxcs1SY-3|DH&mCOycg*?W$N*-sv>4~nWPQE6N70;VSdOik7aRC*Sx07|u&$?^2+kq0QNs81lR!zos`CiGds62`X"
    "R`35p82k$~7Y7zS(Ou2qHh_=%9`aD?jq<HJQE7?VP5tCe)Oz@U{br~tu(J9B&x6IbI(~cCa9f<?F7gGAiVb{*s?zmBK6Q_3L%Zl~$^pI*VQGDEAacB{f-aCL"
    "DvW+dx25yQY7-3_`FMH;eH#B>K2g~N==@!)PV%AP6ue*Hnk6Unh`J#(*T{jhaw~}vF9^Bb-nf%+gLHlmx+O3HBkZLqwaRH;4rbN7q!LpdR4J`<e@TB`^)4`v"
    "%MVy=CY7^`-tGXg9T5HxRDYjE"
)
_layers = None


def layers():
    """Poids, dépliés au premier usage."""
    global _layers
    if _layers is None:
        v = np.frombuffer(zlib.decompress(base64.b85decode(_W)), np.float16).astype(np.float32)
        out, k, n = [], 0, FILTERS
        for shape in ((n, 2, 2 * REACH_ROWS + 1, 2 * REACH_PX + 1), (n,), (n, n), (n,), (n,), (1,)):
            size = int(np.prod(shape))
            out.append(v[k : k + size].reshape(shape))
            k += size
        _layers = out
    return _layers


def from_neighbours(llr):
    """Log-cote du blanc de chaque point d'après les lignes voisines seulement."""
    a, ab, b, bb, c, cb = layers()
    own = np.clip(np.nan_to_num(np.asarray(llr, np.float32)), -30.0, 30.0)
    h, w = own.shape
    out = np.empty((h, w), np.float32)
    for y0 in range(0, h, BLOCK):
        y1 = min(h, y0 + BLOCK)
        top, low = max(0, y0 - REACH_ROWS), min(h, y1 + REACH_ROWS)
        part = own[top:low]
        x = (np.tanh(part / 2.0), np.tanh(part / 8.0))
        s = slice(y0 - top, y1 - top)
        f = np.empty((FILTERS, (y1 - y0) * w), np.float32)
        for i in range(FILTERS):
            r = sum(cv2.filter2D(x[j], cv2.CV_32F, a[i, j], borderType=cv2.BORDER_CONSTANT) for j in (0, 1))
            f[i] = np.maximum(r[s] + ab[i], 0.0).ravel()
        f = np.maximum(b @ f + bb[:, None], 0.0)
        out[y0:y1] = (c @ f + cb[0]).reshape(y1 - y0, w)
        time.sleep(0)  # la réception en cours passe avant
    return np.clip(out, -LIMIT, LIMIT)
