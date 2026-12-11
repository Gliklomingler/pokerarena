"""MCC poker bot for the Bazaar round (heads-up no-limit hold'em with a card market).

Pure standard library: it does not need the mcc helper package, and it keeps working
when a round has no market (all market fields are read with .get).

Ideas
  * own fast 7-card evaluator
  * the opponent's market card is known, so the one card I do not know is enumerated
    exactly instead of simulating a random hand
  * the opponent's range is narrowed by how often he bets, raises and folds
  * the market pick maximises expected equity against a model of the opponent's pick
"""
import random
import time

_DEBUG = False  # tests set this to print swallowed exceptions

# Round 3 (Gavel) auction settings: bid value = equity difference x k x pot; opponent combos sampled per lot;
# after min_obs auctions the bid is the best answer to his observed bids (as fractions of the pot)
GV = {"k": 1.25, "n": 450, "min_obs": 4}

_RK = {r: i for i, r in enumerate("23456789TJQKA")}
_SU = {"c": 0, "d": 1, "h": 2, "s": 3}


def _ci(card):
    return _RK[card[0].upper()] * 4 + _SU[card[1].lower()]


# ------------------------------------------------------------------ evaluator
_HI = [0] * 8192
_STR = [0] * 8192
_TOP5 = [0] * 8192
_TOP3 = [0] * 8192
_TOP2 = [0] * 8192


def _topk(m, k):
    out = 0
    for r in range(12, -1, -1):
        if (m >> r) & 1:
            out |= 1 << r
            k -= 1
            if k == 0:
                break
    return out


for _m in range(8192):
    _HI[_m] = _m.bit_length() - 1 if _m else 0
    _s = 0
    for _h in range(12, 3, -1):
        _need = 31 << (_h - 4)
        if (_m & _need) == _need:
            _s = _h
            break
    if not _s and (_m & 0x100F) == 0x100F:
        _s = 3
    _STR[_m] = _s
    _TOP5[_m] = _topk(_m, 5)
    _TOP3[_m] = _topk(_m, 3)
    _TOP2[_m] = _topk(_m, 2)
_BIT = [1 << (c >> 2) for c in range(52)]
_SI = [1 << (4 * (c & 3)) for c in range(52)]


def _ev(cards, BIT=_BIT, SI=_SI, STR=_STR, TOP5=_TOP5, TOP3=_TOP3, TOP2=_TOP2, HI=_HI):
    """Strength of the best five-card hand in 5 to 7 cards; larger is better."""
    m1 = m2 = m3 = m4 = 0
    sc = 0
    for c in cards:
        b = BIT[c]
        sc += SI[c]
        if m1 & b:
            if m2 & b:
                if m3 & b:
                    m4 |= b
                else:
                    m3 |= b
            else:
                m2 |= b
        else:
            m1 |= b
    f = (sc + 0x3333) & 0x8888
    if f:
        su = 0 if f & 0x8 else (1 if f & 0x80 else (2 if f & 0x800 else 3))
        x = 0
        for c in cards:
            if (c & 3) == su:
                x |= BIT[c]
        st = STR[x]
        if st:
            return 0x800000 | st
        return 0x500000 | TOP5[x]
    if m4:
        return 0x700000 | (HI[m4] << 4) | HI[m1 ^ m4]
    if m3:
        t = HI[m3]
        rest = m2 ^ (1 << t)
        if rest:
            return 0x600000 | (t << 4) | HI[rest]
        st = STR[m1]
        if st:
            return 0x400000 | st
        return 0x300000 | (t << 13) | TOP2[m1 ^ (1 << t)]
    st = STR[m1]
    if st:
        return 0x400000 | st
    if m2:
        hp = HI[m2]
        r2 = m2 ^ (1 << hp)
        if r2:
            lp = HI[r2]
            return 0x200000 | (hp << 8) | (lp << 4) | HI[m1 ^ (1 << hp) ^ (1 << lp)]
        return 0x100000 | (hp << 13) | TOP3[m1 ^ (1 << hp)]
    return TOP5[m1]


# ------------------------------------------------------------------ pre-flop tables
# _S[h]    equity of starting hand class h against a random hand
# _T[h][k] equity of h against "one card of rank k plus a random card"
_S_RAW = "511321326350338348365395408441478512555358537357369360362371400428452488514558367382572380381394404406438458483523571379406413598393406421428448476504536580377397410431634429429445462477516548583390403428436450662454463478497519551581404414425446468481695484498518538561592422435431446476489516716519526552581599450459478471485502522544754558566598632477478486508501522541569578774588595639506510517528542553555577593597798602637529537552561563575589598612625646825653574585595596599614620634644660661666849"
_T_RAW = "650519497509494492497472488484491514512341318342344346333326318314305305308304344394298336338330332329326335318326312383406380316340334334338316334320298320386410391409303313310313308314319304293420411407407395313314288307294318302297449456440437423418322303310309304314314490470456443450431446316304312328312322526484477462472465471460321304322326317584501494503494478479485498335299302321611532519509508500506505494504346321319654549532514524509517526504520523345312711573577557548544547546536554559551350361351384352346367365358345331356358353695668536537518504500521514523510517529451372340362349340346342340343343354345462374412345354346350341326344338326335460410403404331328317322328322355340332468408418421431338310322323328322317323494441442425420436320308313313316324302511479468458460448434340311314324322320544519482488488470470472340326314326326558573507504492511484492473336316329314576604517535514515491498496508344331310592653558543538532540527518529523349323618702584574567557548546544551567574353379425362369374366370349370344356360351486384368390391398382372368375375369374719720696537532535524539535551529544546498479393349362372363354370370346368354498493414427351344345344341355349356348490476430444430354334336333336343339356496501458455453458349322329340332320333512522480466458464459349310326326311321537549508487482480488473357315334346319569550560498490477494492505336324342326576588618517514526518496508502352324324597602636532553543542528528522542355322632630700560560560554558546574559552366399440435364386367348355348366366363363489414442389389383385381372390373381378507504430393408404414393389394400379376725735724702556567544529534563546546561491486494418373378358364372360369367374518505492431464368364360352363351356342528518520470467458361348349334349353334540532520478486475463368322341341343348552543545520491478486482360336327335319572555558555506511498496512378324337312579576586610518527504522508537346324328604611589637540548538537528522551370322629620641716572566560561555566580582385414451446434338350342368344341356344351505432452432373381374366367372375379356517512430456386384380391382366384393392526511507443405404401396398384408396394746753746747728577574561570558568558594516527515504432409368362366362364394364532535522511470474397369354354383352361538542542531500492485396361353356344347562568560541521490498484387344345354342574569561555559479492505501392342326330578594582573613537520511522514379320338615611606586641548524529542550544392336643617634617691569558559566557559562376441455444432454365362348343344329350346515446457444448360363356363371355372358538503460446468391365376389371377376368546535529464490406397396390378386413407558546544534453434409403391408406407419772775754744761744589586581581574604582552543541546529478436375363380376376395570555557544543516495432375377352369375586564552566568526513500430361351362354588580582552561579520509529408348368354606588594556589596518534514522422335338613608611588609631562562527548532414334644633625618622696560563568576532562428465468477464457458346346350348334345350530463479458445475374361359353357344358544530483480474464382360380390363375362535556538484481491405375376376358376370579557556540495510430404384373400383401581584550566554498453409412416400411401783778769766774782773595606598589613602574582592552533557510466369364384374374574569564545556562545512492366373363372593592576578583595585548522466344363362606614604598581596607529532529461350359613606614610606597644557549562546462350642631627613624629700569573558558582467519494506483469469470361340348346360343557503493501490487483374362350347356352538536501498497494483366364360361346340561554557511505489498402388356354373365578560566566530520496417382375391400398581571544557567529522452391409389398392592597596579584574535506406397410422423805780788779777782791784618624625621628595598579584590571575528526388390373390594596586589597585593578536521390358376613606598601602594606608539556494370375642631609606603617609642551564572515348642646632636629610634684581574572548501560527506498482486516498357345346358354562554533510512524494504375344358375362579554551526501495509513366371356362374581565567535515515504516398356372363381574590578566552531534516418372377394381602582582590581554527534466374389393384602600608605583599570552499396434404412609612596611605582599585535416399410418806811802792784794791801812641622634640608615624609598604611597597554391408394621623598600608621618627620567571383394644654630632626620625639672576578560374658657631626624632635642706590568599555584526522503526500518520510363343358358576589522514516529507507526371353351354587587592533541532523520522386376374354598589571568540534538520530410382354363601586572577594510526529540418364376361614598595577578604535549534464379385385619610606595596597611559552495403400397627622624599596604618595550537398426425637624634615642618610628598582422445417815827812802808811817805812838639662639638623631601603611629628624640619383381646639620628627621626619623667558606367637653630638635629647640638711585589594649549539538532537508520520523364350351592646577552538542521528524532382352361605599608555548552522544536548396350365602602594618551546548541543548385360366611610614595607555548536548533423380369618603599602599623552539552553455385394630623608612616599620553567556501389398625633626616622641615649568570526414397651645644647631630625618638602589426417630654656622638634634633647649625409414838830816812820813816818822829858655661630624640635630621610638621635672651381667650650644634643646640642649704588653668589541550558548556556543549556364355603655563567544556541545557542552386350597626659565550560556528563557561388384622605613661569568559566553551571402370639635621620678560598554567556567426384634634612605619661571583573569577443380634624636626624606660577582576576488382650631640620646618632675575590583554395647654640632651645650634677599604597411667641649650656640627632635682603618415662664658648627653637651648653684659400857844824820829836831828820842847888678647635635640637636630650642651662704693722599580574568554561559561564574588382654722597593594577573580570572576580406651644722593586605596578556586586594406659652647708582585587604574591576597411620646636642692597605586572572572578414662628643644649707586591579588596611438662646664648652658713601591593610579501673658661647631639645713598599606612529680679672653646644654664707619609615569688678674652649660649641660728604612622665659667640650662653656682662726612662673676651657658648663660656664680733706852867852849835839846832844846855861910"
_S = [int(_S_RAW[i * 3:i * 3 + 3]) / 1000.0 for i in range(169)]
_T = [[int(_T_RAW[(h * 13 + k) * 3:(h * 13 + k) * 3 + 3]) / 1000.0 for k in range(13)]
      for h in range(169)]


def _cls(a, b):
    ra = a >> 2
    rb = b >> 2
    if ra < rb:
        ra, rb = rb, ra
    if ra != rb and (a & 3) == (b & 3):
        return ra * 13 + rb
    return rb * 13 + ra


# equity of "this rank plus a random card" against a random hand (value of a clash)
_S1 = []
for _r in range(13):
    _a = _r * 4
    _tot = 0.0
    for _c in range(52):
        if _c != _a:
            _tot += _S[_cls(_a, _c)]
    _S1.append(_tot / 51.0)

# all 1326 starting hands by strength, strongest first (quantiles of a raising range)
_SQ = sorted((_S[_cls(_x, _y)] for _x in range(52) for _y in range(_x + 1, 52)), reverse=True)


def _sq(frac):
    i = int(frac * 1326)
    return _SQ[0 if i < 0 else (1325 if i > 1325 else i)]


# Seesaw round: effective pre-flop equity (win + half of the splits) per hand class,
# against an opponent who always says high (_SH) and one who says high with the better
# half of his hands and low with the rest (_SM)
_SH_RAW = "607570564581574570575584588595604612624601610578585570580584584587602614621651598596629599589593591587590611613618632607611615644586592605603602612618628645590592617632658615613608598611616620646583619614613628678617619631623620640654605607612617626646700638644633632646652610617614623636643643721645643656663673622615619630635639655682747669673677672609619616636637644653670686779677677688626624625641637655651681690689793693681638635643638639656651669693694703827705645659664665658664666679707709702715850"
_SM_RAW = "454555563557553536531513509490492475463570442552560544550545525511503487475475569560436549552551534520510499482470459576562559436552539542526504491483479467563555556566444548548524508494479471465546551553542558456534535520509487478474552543547548554554471543528508495483469541540528534539539553490531517518491484523525516521527533542550514540523510483510516505510511520523538555545528510500498492494490496504502530537531561522492493496485483480497490502521520527593515481491484484479474480491515517514518617"
_SH = [int(_SH_RAW[i * 3:i * 3 + 3]) / 1000.0 for i in range(169)]
_SM = [int(_SM_RAW[i * 3:i * 3 + 3]) / 1000.0 for i in range(169)]


def _eq_vs_pair(a, b, pr):
    """Rough pre-flop equity of my two cards against a pocket pair of rank pr."""
    ra = a >> 2
    rb = b >> 2
    if ra == rb:
        if ra > pr:
            return 0.81
        if ra < pr:
            return 0.19
        return 0.5
    hi = ra if ra > rb else rb
    lo = rb if ra > rb else ra
    s = 0.03 if (a & 3) == (b & 3) else 0.0
    if hi == pr or lo == pr:
        other = lo if hi == pr else hi
        return (0.32 if other > pr else 0.10) + s
    if lo > pr:
        return 0.45 + s
    if hi > pr:
        return 0.29 + s
    return 0.14 + s


def _bucket(ratio):
    if ratio < 0.4:
        return 0
    if ratio < 0.8:
        return 1
    if ratio < 1.4:
        return 2
    if ratio < 2.6:
        return 3
    return 4


def _range_eq(rows, frac, beta):
    """My equity against a range: the strongest `frac` of the opponent's hands at full
    weight and the rest at weight `beta`.  rows = (strength, my equity, weight), sorted
    strongest first."""
    tot = 0.0
    for r in rows:
        tot += r[2]
    if tot <= 0.0:
        return 0.5
    lim = frac * tot
    acc = 0.0
    num = 0.0
    den = 0.0
    for _hs, eq, w in rows:
        nxt = acc + w
        if nxt <= lim:
            m = w
        elif acc < lim:
            m = (lim - acc) + (nxt - lim) * beta
        else:
            m = w * beta
        acc = nxt
        num += m * eq
        den += m
    if den <= 1e-12:
        return rows[0][1] if rows else 0.5
    return num / den


# prior fold frequency of the opponent against my post-flop bets, by size bucket
_FPRIOR = (0.22, 0.33, 0.44, 0.62, 0.82)
_FW = 5.0


class Bot:
    def __init__(self):
        self.rng = random.Random()
        self._reset()

    # ------------------------------------------------------------ memory
    def _reset(self):
        self.pk_n = 0             # hands with a known opponent pick
        self.pk_idx = [0, 0, 0]   # how often he picked index 0 / 1 / 2
        self.pk_top = 0           # how often he picked the highest market card
        self.gs_n = 0             # showdowns without a clash
        self.gs_ok = 0            # ... where his pick was the "greedy" one
        self.fb = [[0, 0] for _ in range(5)]   # post-flop: [folds, bets of mine] by size
        self.pfb = [[0, 0] for _ in range(3)]  # pre-flop: [folds, raises of mine] by size
        self.cb = [0, 0]    # post-flop: he bets when he could check    [bets, chances]
        self.vb = [0, 0]    # post-flop: he raises when facing my bet   [raises, chances]
        self.pf = [0, 0]    # pre-flop: he raises when not facing a raise
        self.pfv = [0, 0]   # pre-flop: he re-raises when facing my raise
        self.variant = None
        self.sd_high = 0    # seesaw: how often he said high / low
        self.sd_low = 0
        self.mm = [0, 0]    # seesaw: [folds, shoves of mine] when our calls differed
        self.gv_obs = []    # gavel: his bids as fractions of the pot at the auction (last 40)
        self.clock = None   # my time bank at my last decision
        self.clock0 = None
        self.n_deals = None
        self.h_id = None
        try:
            self.ms_eval = self._calibrate()
        except Exception:
            self.ms_eval = 0.003
        self._new_hand(None)

    def _new_hand(self, hid):
        self.h_id = hid
        self.h_seen = 0
        self.h_pending = None
        self.h_acts = 0
        self.h_cache = {}
        self.h_market = None
        self.h_last = None
        self.h_last_street = None
        self.h_button = None
        self.h_opp_raised = False     # he raised before the flop
        self.h_opp_reraised = False   # ... over a raise of mine
        self.h_opp_called = None      # he called my pre-flop raise (size bucket)
        self.h_opp_passive = False    # he limped or checked his option
        self.h_stack = None           # my stack at my last decision
        self.h_mm_bet = False         # I shoved the river while our seesaw calls differed
        self.h_side_seen = False      # his seesaw call of this hand is counted
        self.h_gv_pot = None          # gavel: the pot at this hand's auction

    @staticmethod
    def _est(pair, prior, weight):
        return (pair[0] + prior * weight) / (pair[1] + weight)

    # ------------------------------------------------------------ callbacks
    def on_match_start(self, info):
        try:
            self._reset()
            self.variant = info.get("variant")
        except Exception:
            pass

    def on_hand_start(self, hand):
        try:
            self._new_hand(hand.get("hand"))
            mk = hand.get("market")
            if mk:
                self.h_market = [_ci(c) for c in mk]
        except Exception:
            pass

    def on_hand_end(self, result):
        try:
            opp_pick = result.get("opp_pick")
            clash = result.get("clash")
            market = self.h_market
            if market and opp_pick in (0, 1, 2) and len(market) == 3:
                self.pk_n += 1
                self.pk_idx[opp_pick] += 1
                ranks = [c >> 2 for c in market]
                if ranks[opp_pick] == max(ranks):
                    self.pk_top += 1
                oh = result.get("opp_hole")
                if oh and not clash:
                    k = market[opp_pick]
                    hidden = [c for c in [_ci(x) for x in oh] if c != k]
                    if len(hidden) == 1:
                        self.gs_n += 1
                        if self._gpick(hidden[0], market) == opp_pick:
                            self.gs_ok += 1
            showdown = result.get("showdown")
            delta = result.get("delta", 0) or 0
            # seesaw bookkeeping
            self._note_side(result.get("opp_side"))
            # gavel: his bid as a fraction of the pot
            ob = result.get("opp_bid")
            if ob is not None and self.h_gv_pot:
                self.gv_obs.append(min(1.0, float(ob) / self.h_gv_pot))
                if len(self.gv_obs) > 40:
                    self.gv_obs.pop(0)
            if self.h_mm_bet:
                self.mm[1] += 1
                if not showdown and delta > 0:
                    self.mm[0] += 1
                self.h_mm_bet = False
                self.h_pending = None
            pend = self.h_pending
            if pend is not None:
                folded = None
                if showdown:
                    folded = False
                elif delta > 0:
                    folded = True
                if folded is not None:
                    tab = self.pfb if pend[0] == "pre" else self.fb
                    tab[pend[1]][1] += 1
                    if folded:
                        tab[pend[1]][0] += 1
                    st2 = self.pfv if pend[0] == "pre" else self.vb
                    st2[1] += 1
            elif self.h_acts == 0 and not showdown and delta > 0:
                self.pf[1] += 1          # he folded the button before I acted
            elif (showdown and self.h_last == "check" and self.h_last_street == "river"
                  and self.h_button is False):
                self.cb[1] += 1          # he checked behind on the river
            self.h_pending = None
        except Exception:
            if _DEBUG:
                import traceback
                traceback.print_exc()

    # ------------------------------------------------------------ market pick
    @staticmethod
    def _gpick(x, market):
        """The pick of a 'greedy' player holding card x: best pre-flop strength."""
        best = 0
        bv = -1.0
        for j in range(len(market)):
            v = _S[_cls(x, market[j])]
            if v > bv:
                bv = v
                best = j
        return best

    def _index_biased(self):
        n = self.pk_n
        return n >= 6 and max(self.pk_idx) >= 0.85 * n

    def _greedy_pred(self):
        n = self.pk_n
        if n < 5:
            return 0.75
        top = self.pk_top / float(n)
        return max(0.0, min(0.95, (top - 0.40) / 0.40))

    def _greedy_conf(self):
        if self._index_biased():
            return 0.0
        sd = (self.gs_ok + 1.0) / (self.gs_n + 2.0)
        return max(0.0, min(self._greedy_pred(), sd, 0.93))

    def _opp_pick_dist(self, mine, market):
        n = self.pk_n
        if self._index_biased():
            return [(self.pk_idx[i] + 0.2) / (n + 0.6) for i in range(3)]
        emp = [(self.pk_idx[i] + 1.0) / (n + 3.0) for i in range(3)]
        cnt = [0, 0, 0]
        tot = 0
        for x in range(52):
            if x == mine or x in market:
                continue
            cnt[self._gpick(x, market)] += 1
            tot += 1
        g = self._greedy_pred()
        return [g * cnt[i] / float(tot) + (1.0 - g) * emp[i] for i in range(3)]

    def pick(self, state):
        try:
            return self._pick(state)
        except Exception:
            if _DEBUG:
                import traceback
                traceback.print_exc()
            return 0

    def _pick(self, st):
        hid = st.get("hand")
        if hid != self.h_id:
            self._new_hand(hid)
        mine = _ci(st["hole"][0])
        market = [_ci(c) for c in st["market"]]
        self.h_market = market
        if len(market) != 3:
            return 0
        q = self._opp_pick_dist(mine, market)
        s1 = _S1[mine >> 2]
        best = 0
        best_ev = -1.0
        for j in range(3):
            row = _T[_cls(mine, market[j])]
            v = q[j] * s1
            for i in range(3):
                if i != j:
                    v += q[i] * row[market[i] >> 2]
            if v > best_ev + 1e-12:
                best_ev = v
                best = j
        return int(best)

    # ------------------------------------------------------------ seesaw (round 2)
    def _note_side(self, opp_side):
        if opp_side in ("high", "low") and not self.h_side_seen:
            self.h_side_seen = True
            if opp_side == "high":
                self.sd_high += 1
            else:
                self.sd_low += 1

    def _p_always_high(self):
        """Probability that he always says high (a bot that ignores the rule)."""
        if self.sd_low > 0:
            return 0.0
        return 0.3 / (0.3 + 0.7 * (0.55 ** self.sd_high))

    def _mm_fold(self):
        """How often he folds when I shove the river while our calls differ."""
        return (self.mm[0] + 1.2) / (self.mm[1] + 3.2)

    def seesaw(self, state):
        try:
            return self._seesaw(state)
        except Exception:
            if _DEBUG:
                import traceback
                traceback.print_exc()
            return "high"

    def _seesaw(self, st):
        hid = st.get("hand")
        if hid != self.h_id:
            self._new_hand(hid)
        self.variant = st.get("variant") or self.variant or "seesaw"
        hole = [_ci(c) for c in st["hole"]]
        board = [_ci(c) for c in st["board"]]
        rows = self.h_cache.get("raw5")
        if rows is None:
            rows = self._build_rows(hole, board, [], None, None, 2)
            self.h_cache["raw5"] = rows
        x = _range_eq(rows, 1.0, 1.0)      # how much of his range my hand beats
        thr = 0.5
        if (st.get("pot", 0) or 0) < 200:
            # the river is still bet: with "low" against an always-high bot the showdown
            # is a split and my shove is free, so "high" needs a better hand
            thr += 0.5 * self._p_always_high() * self._mm_fold()
        return "high" if x > thr else "low"

    def _seesaw_rows(self, rows, my_side):
        """River rows once both of us said the same thing (rows: strongest first).
        high/high: he holds the better part of his range unless he always says high;
        low/low: the worse hand wins, so strengths are mirrored and he holds the worse part."""
        tot = 0.0
        for r in rows:
            tot += r[2]
        out = []
        acc = 0.0
        if my_side == "high":
            a = self._p_always_high()
            lim = 0.55 * tot
            low_w = a + (1.0 - a) * 0.06
            for hs, eq, w in rows:
                out.append((hs, eq, w if acc < lim else w * low_w))
                acc += w
            return out
        lim = 0.5 * tot
        for hs, eq, w in rows:
            out.append((-hs, 1.0 - eq, w * 0.06 if acc < lim else w))
            acc += w
        out.sort(reverse=True)
        return out

    def _build_rows_seesaw(self, hole, board, level):
        """Flop / turn rows for the seesaw round: per possible opponent hand my EFFECTIVE
        equity = P(win) + P(split) / 2, when both of us say high or low on the river
        (I say high when I beat more than half of his range; he always says high with
        probability a, otherwise he says high with the better half of his hands)."""
        ev = _ev
        rng = self.rng
        rnd = rng.random
        t0 = time.perf_counter()
        budget = self._budget(level)
        dead = set(hole)
        dead.update(board)
        deck = [c for c in range(52) if c not in dead]
        n = len(deck)
        nb = len(board)
        jn = 64 if budget >= 2400 else (48 if budget >= 1300 else 34)
        cands = []
        seen = set()
        guard = 0
        while len(cands) < jn and guard < 5000:
            guard += 1
            i = int(rnd() * n)
            j = int(rnd() * n)
            if i == j:
                continue
            key = (i, j) if i < j else (j, i)
            if key in seen:
                continue
            seen.add(key)
            cands.append([deck[i], deck[j], 1.0])
        lo_thr, lo_w, hi_thr, hi_w = 0.0, 1.0, 2.0, 1.0   # seesaw: ranges stay wide, nobody folds
        if lo_w < 1.0 or hi_w < 1.0:
            for c in cands:
                s = _S[_cls(c[0], c[1])]
                if s < lo_thr:
                    c[2] *= lo_w
                elif s >= hi_thr:
                    c[2] *= hi_w
        jl = len(cands)
        rn = max(8, budget // (jl + 1))
        if nb == 4:
            rng.shuffle(deck)
            runs = [[c] for c in deck[:rn]]
        else:
            runs = []
            while len(runs) < rn:
                i = int(rnd() * n)
                j = int(rnd() * n)
                if i != j:
                    runs.append([deck[i], deck[j]])
        a = self._p_always_high()
        b = 1.0 - a
        tot = [0.0] * jl
        cnt = [0] * jl
        for ro in runs:
            full = board + ro
            m = ev(hole + full)
            sc = []
            tw = 0.0
            below = 0.0
            for j in range(jl):
                c = cands[j]
                c1 = c[0]
                c2 = c[1]
                if c1 in ro or c2 in ro:
                    continue
                o = ev([c1, c2] + full)
                w = c[2]
                sc.append((o, j, w))
                tw += w
                if o < m:
                    below += w
                elif o == m:
                    below += 0.5 * w
            if tw <= 0.0:
                continue
            me_high = below > 0.5 * tw
            sc.sort()
            acc = 0.0
            half = 0.5 * tw
            for o, j, w in sc:
                opp_high = (acc + 0.5 * w) > half
                acc += w
                if me_high:
                    if m > o:
                        tot[j] += a + (b if opp_high else 0.0)
                    elif m < o:
                        tot[j] -= a + (b if opp_high else 0.0)
                elif not opp_high:
                    if m < o:
                        tot[j] += b
                    elif m > o:
                        tot[j] -= b
                cnt[j] += 1
        rows = []
        for j in range(jl):
            if cnt[j]:
                c = cands[j]
                rows.append((ev([c[0], c[1]] + board), 0.5 + 0.5 * tot[j] / cnt[j], c[2]))
        rows.sort(reverse=True)
        used = len(runs) * (jl + 1) + jl
        obs = (time.perf_counter() - t0) * 1000.0 / max(1, used)
        cur = self.ms_eval
        if obs > 5.0 * cur:
            obs = 5.0 * cur
        if obs > 0.0:
            self.ms_eval = 0.8 * cur + 0.2 * obs
        return rows

    # ------------------------------------------------------------ gavel (round 3)
    def gavel(self, state):
        try:
            return self._gavel(state)
        except Exception:
            if _DEBUG:
                import traceback
                traceback.print_exc()
            return [0, 0]

    def _gavel(self, st):
        hid = st.get("hand")
        if hid != self.h_id:
            self._new_hand(hid)
        hole = [_ci(c) for c in st["hole"]]
        board = [_ci(c) for c in st["board"]]
        lots = [_ci(c) for c in st["lots"]]
        pot = int(st.get("pot", 0) or 0)
        self.h_gv_pot = pot
        if len(hole) != 2 or len(board) != 4 or len(lots) != 3 or pot <= 0:
            return [0, 0]
        dead = set(hole)
        dead.update(board)
        dead.update(lots)
        deck = [c for c in range(52) if c not in dead]
        lo_thr, lo_w, hi_thr, hi_w = self._pre_bounds()
        combos = []
        for i in range(len(deck)):
            a = deck[i]
            for j in range(i + 1, len(deck)):
                b = deck[j]
                s = _S[_cls(a, b)]
                combos.append((a, b, lo_w if s < lo_thr else (hi_w if s >= hi_thr else 1.0)))
        n = GV["n"] if (self.clock is None or self.clock > 250) else GV["n"] // 3
        if len(combos) > n:
            combos = self.rng.sample(combos, n)
        boards = [board + [x] for x in lots]
        mine = [_ev(hole + bd) for bd in boards]
        eq = [0.0, 0.0, 0.0]
        lose = 0.0   # my equity when he wins: he takes the lot that makes his best hand
        tw = 0.0
        for a, b, w in combos:
            best_o = -1
            e_his = 0.0
            for k in range(3):
                o = _ev([a, b] + boards[k])
                m = mine[k]
                e = 1.0 if m > o else (0.5 if m == o else 0.0)
                eq[k] += w * e
                if o > best_o:
                    best_o = o
                    e_his = e
            lose += w * e_his
            tw += w
        if tw <= 0.0:
            return [0, 0]
        eq = [x / tw for x in eq]
        best = max(range(3), key=lambda k: eq[k])
        scale = GV["k"] * pot
        bid = self._bid(pot, eq[best] * scale, lose / tw * scale, sum(eq) / 3.0 * scale)
        return [int(max(0, min(pot, bid))), int(best)]

    def _bid(self, pot, u_win, u_lose, u_tie):
        """Half the value of winning is the bid that cannot be exploited (the loser is paid the bid); once his bids
        are known, the bid that does best against them."""
        fair = int(round(0.5 * (u_win - u_lose)))
        obs = self.gv_obs
        if len(obs) < GV["min_obs"]:
            return fair
        his = [min(pot, int(round(x * pot))) for x in obs]
        best_b = fair
        best_v = None
        for b in sorted({0, 1, fair} | {h + 1 for h in his}):
            if b < 0 or b > pot:
                continue
            v = 0.0
            for h in his:
                if b > h:
                    v += u_win - b
                elif b < h:
                    v += u_lose + h
                else:
                    v += u_tie
            if best_v is None or v > best_v + 1e-9:
                best_v = v
                best_b = b
        return best_b

    # ------------------------------------------------------------ act
    def act(self, state):
        try:
            a = self._legal(self._act(state), state)
        except Exception:
            if _DEBUG:
                import traceback
                traceback.print_exc()
            a = self._fallback(state)
        try:
            self._note_action(state, a)
        except Exception:
            pass
        return a

    @staticmethod
    def _fallback(st):
        try:
            legal = st.get("legal") or []
            if "check" in legal:
                return {"action": "check"}
            if "call" in legal and st.get("to_call", 0) * 4 <= st.get("pot", 0):
                return {"action": "call"}
            if "fold" in legal:
                return {"action": "fold"}
        except Exception:
            pass
        return {"action": "check"}

    @staticmethod
    def _legal(a, st):
        legal = st.get("legal") or []
        name = a.get("action") if isinstance(a, dict) else None
        if name == "raise":
            if "raise" in legal:
                lo = int(st["min_raise"])
                hi = int(st["max_raise"])
                try:
                    amt = int(a.get("amount", lo))
                except Exception:
                    amt = lo
                if amt < lo:
                    amt = lo
                if amt > hi:
                    amt = hi
                return {"action": "raise", "amount": amt}
            name = "call" if "call" in legal else "check"
        if name == "call" and "call" not in legal:
            name = "check"
        if name == "check" and "check" not in legal:
            name = "fold"
        if name == "fold" and "fold" not in legal:
            name = "check"
        if name not in legal:
            if "check" in legal:
                name = "check"
            elif "fold" in legal:
                name = "fold"
            elif legal:
                name = legal[0]
            else:
                name = "check"
        return {"action": name}

    def _note_action(self, st, a):
        self.h_last = a.get("action")
        self.h_last_street = st.get("street")
        self.h_pending = None
        if a.get("action") == "raise":
            to_call = st.get("to_call", 0)
            pot = st.get("pot", 0)
            my_bet = st.get("my_street_bet", 0)
            if st.get("board"):
                extra = a["amount"] - my_bet - to_call
                self.h_pending = ("post", _bucket(extra / float(max(1, pot + to_call))))
            else:
                amt = a["amount"]
                self.h_pending = ("pre", 0 if amt <= 8 else (1 if amt <= 24 else 2))

    def _observe(self, st):
        hist = st.get("history") or []
        for e in hist[self.h_seen:]:
            if e[1] != "opp":
                continue
            action = e[2]
            if action not in ("fold", "check", "call", "raise"):
                continue
            pre = (e[0] == "preflop")
            pend = self.h_pending
            if pre:
                if action == "raise":
                    self.h_opp_raised = True
                    if pend is not None:
                        self.h_opp_reraised = True
                elif action == "call" and pend is not None:
                    self.h_opp_called = pend[1]
                elif action in ("call", "check") and pend is None:
                    self.h_opp_passive = True
            if pend is not None:
                self.h_pending = None
                tab = self.pfb if pend[0] == "pre" else self.fb
                tab[pend[1]][1] += 1
                if action == "fold":
                    tab[pend[1]][0] += 1
                st2 = self.pfv if pre else self.vb
            else:
                st2 = self.pf if pre else self.cb
            st2[1] += 1
            if action == "raise":
                st2[0] += 1
        self.h_seen = len(hist)

    def _level(self, st):
        """2 = full accuracy, 1 = fewer samples, 0 = no simulation (time bank is low)."""
        clock = st.get("clock_ms")
        if clock is None:
            return 2
        try:
            clock = float(clock)
        except Exception:
            return 2
        hand = st.get("hand") or 0
        if self.clock0 is None:
            self.clock0 = clock
            self.n_deals = max(1.0, hand + (clock - 500.0) / 15.0)
        left = max(1.0, self.n_deals - hand)
        per = (clock - 80.0) / left
        if clock < 120.0 or per < 2.5:
            return 0
        if clock < 300.0 or per < 7.0:
            return 1
        return 2

    def _act(self, st):
        hid = st.get("hand")
        if hid != self.h_id:
            self._new_hand(hid)
        self.h_acts += 1
        self.h_button = bool(st.get("button", False))
        try:
            self._observe(st)
        except Exception:
            if _DEBUG:
                import traceback
                traceback.print_exc()
        hole = [_ci(c) for c in st["hole"]]
        board = [_ci(c) for c in (st.get("board") or [])]
        market = [_ci(c) for c in (st.get("market") or [])]
        if market and self.h_market is None:
            self.h_market = market
        lots = st.get("lots")
        if lots and st.get("river"):
            rv = _ci(st["river"])
            market = [_ci(c) for c in lots if _ci(c) != rv]   # gavel: the two lots not chosen are out of play
            if len(board) == 4:
                board = board + [rv]                         # the turn is bet with the river known
        clash = bool(st.get("clash", False))
        opp_pick = st.get("opp_pick")
        known = None
        if market and not clash and opp_pick in (0, 1, 2) and opp_pick < len(market):
            k = market[opp_pick]
            if k not in hole:
                known = k
        v = st.get("variant")
        if v:
            self.variant = v
        self.h_stack = st.get("my_stack")
        self.clock = st.get("clock_ms", self.clock)
        my_side = st.get("my_side")
        opp_side = st.get("opp_side")
        if my_side is not None and opp_side is not None:
            self.variant = "seesaw"
            self._note_side(opp_side)
            if my_side != opp_side:
                # the showdown is a split whatever the cards: a shove cannot lose, a fold can
                if "raise" in st["legal"]:
                    self.h_mm_bet = True
                    return {"action": "raise", "amount": st["max_raise"]}
                return {"action": "call"} if st.get("to_call", 0) > 0 else {"action": "check"}
        level = self._level(st)
        if not board:
            return self._preflop(st, hole, market, known, opp_pick)
        if level <= 0 or len(hole) != 2:
            return self._cheap(st, hole, board)
        return self._postflop(st, hole, board, market, known, opp_pick, level)

    # ------------------------------------------------------------ pre-flop
    def _pre_eq(self, hole, market, known, opp_pick):
        cls = _cls(hole[0], hole[1])
        if self.variant == "seesaw":
            a = self._p_always_high()
            return a * _SH[cls] + (1.0 - a) * _SM[cls]
        if known is None:
            return _S[cls]
        kr = known >> 2
        e = _T[cls][kr]
        g = self._greedy_conf()
        if g > 0.05:
            # a greedy picker who took a low card usually holds the matching pair
            dead = set(hole)
            dead.update(market)
            low = 1.0 - g
            tw = 0.0
            pw = 0.0
            n = 0
            npair = 0
            for x in range(52):
                if x in dead:
                    continue
                w = 1.0 if self._gpick(x, market) == opp_pick else low
                tw += w
                n += 1
                if (x >> 2) == kr:
                    pw += w
                    npair += 1
            if tw > 0.0 and n > 0:
                base = npair / float(n)
                pp = pw / tw
                if pp > base + 0.04:
                    ep = _eq_vs_pair(hole[0], hole[1], kr)
                    e_np = (e - base * ep) / (1.0 - base)
                    e = (1.0 - pp) * e_np + pp * ep
        return max(0.02, min(0.98, e))

    def _preflop(self, st, hole, market, known, opp_pick):
        legal = st["legal"]
        to_call = st.get("to_call", 0)
        pot = st.get("pot", 3)
        my_bet = st.get("my_street_bet", 0)
        opp_bet = st.get("opp_street_bet", 0)
        button = bool(st.get("button", False))
        can_raise = "raise" in legal
        hi = st.get("max_raise", 0)
        e = self.h_cache.get("pre")
        if e is None:
            e = self._pre_eq(hole, market, known, opp_pick)
            self.h_cache["pre"] = e

        if opp_bet <= 2:
            if to_call > 0:
                # button, first to act
                if can_raise:
                    if e >= 0.60:
                        amt = 6 if e < 0.68 else (7 if e < 0.75 else 8)
                        return {"action": "raise", "amount": amt}
                    steal = self._est(self.pfb[0], 0.30, 6.0)
                    if e >= 0.47 or (steal > 0.5 and e >= 0.36):
                        return {"action": "raise", "amount": 5}
                limp_raise = self._est(self.pf, 0.35, 6.0)
                if e >= 0.40 or (e >= 0.33 and limp_raise < 0.45):
                    return {"action": "call"}
                return {"action": "fold"}
            # big blind after a limp
            if can_raise and e >= 0.62:
                return {"action": "raise", "amount": 8 if e < 0.72 else 10}
            return {"action": "check"}

        # facing a raise
        if my_bet > 2:
            f = self._est(self.pfv, 0.12, 8.0)
        else:
            f = self._est(self.pf, 0.45, 6.0)
        if opp_bet > 30:
            f *= 0.55
        elif opp_bet > 12:
            f *= 0.75
        f = max(0.03, min(1.0, f))
        e_adj = e - 0.21 * (1.0 - f)
        price = to_call / float(pot + to_call)
        all_in_call = (not can_raise) or to_call >= st.get("my_stack", 0)
        if not all_in_call and e_adj >= 0.64:
            target = 3 * opp_bet
            if target >= 0.45 * hi:
                target = hi
            return {"action": "raise", "amount": target}
        if all_in_call:
            margin = 0.01
        else:
            margin = 0.02 if button else 0.05
            if to_call > 20:
                margin += 0.03
        if e_adj >= price + margin:
            return {"action": "call"}
        return {"action": "fold"}

    # ------------------------------------------------------------ post-flop
    def _fold_est(self, ratio):
        b = _bucket(ratio)
        f, n = self.fb[b]
        return (f + _FPRIOR[b] * _FW) / (n + _FW)

    def _build_rows(self, hole, board, market, known, opp_pick, level):
        """One row per possible opponent hand: (his strength now, my equity, weight)."""
        ev = _ev
        rng = self.rng
        t0 = time.perf_counter()
        budget = self._budget(level)
        k = 0
        dead = set(hole)
        dead.update(board)
        dead.update(market)
        deck = [c for c in range(52) if c not in dead]
        n = len(deck)
        nb = len(board)
        if known is not None:
            g = self._greedy_conf()
            cands = []
            if g > 0.02:
                low = 1.0 - g
                for x in deck:
                    cands.append(
                        (known, x, 1.0 if self._gpick(x, market) == opp_pick else low))
            else:
                for x in deck:
                    cands.append((known, x, 1.0))
        else:
            if nb >= 5:
                m = budget
            else:
                m = max(40, budget // 16)
            if n * (n - 1) // 2 <= m:
                cands = [(deck[i], deck[j], 1.0) for i in range(n) for j in range(i + 1, n)]
            else:
                cands = []
                rnd = rng.random
                while len(cands) < m:
                    i = int(rnd() * n)
                    j = int(rnd() * n)
                    if i != j:
                        cands.append((deck[i], deck[j], 1.0))
        # what he did before the flop says something about his two cards
        lo_thr, lo_w, hi_thr, hi_w = self._pre_bounds()
        if self.variant == "seesaw":
            lo_w = hi_w = 1.0      # seesaw: ranges stay wide, nobody folds before the river
        if lo_w < 1.0 or hi_w < 1.0:
            tmp = []
            for a, b, w in cands:
                s = _S[_cls(a, b)]
                if s < lo_thr:
                    w *= lo_w
                elif s >= hi_thr:
                    w *= hi_w
                tmp.append((a, b, w))
            cands = tmp
        rows = []
        base = hole + board
        if nb >= 5:
            mine = ev(base)
            for a, b, w in cands:
                o = ev([a, b] + board)
                rows.append((o, 1.0 if mine > o else (0.5 if mine == o else 0.0), w))
        elif nb == 4:
            # k rivers per opponent hand; with a large budget this is every river (exact)
            k = max(3, min(n - (1 if known is not None else 2), budget // max(1, len(cands))))
            rng.shuffle(deck)
            cache = {}
            pos = 0
            for a, b, w in cands:
                ob = [a, b] + board
                hs = ev(ob)
                win = 0
                cnt = 0
                while cnt < k:
                    r = deck[pos % n]
                    pos += 1
                    if r == a or r == b:
                        continue
                    mm = cache.get(r)
                    if mm is None:
                        mm = cache[r] = ev(base + [r])
                    o = ev(ob + [r])
                    if mm > o:
                        win += 2
                    elif mm == o:
                        win += 1
                    cnt += 1
                rows.append((hs, win / (2.0 * k), w))
        else:
            k = max(2, budget // (2 * max(1, len(cands))))
            rnd = rng.random
            for a, b, w in cands:
                ob = [a, b] + board
                hs = ev(ob)
                win = 0
                cnt = 0
                while cnt < k:
                    i = int(rnd() * n)
                    j = int(rnd() * n)
                    if i == j:
                        continue
                    r1 = deck[i]
                    r2 = deck[j]
                    if r1 == a or r1 == b or r2 == a or r2 == b:
                        continue
                    ext = [r1, r2]
                    mm = ev(base + ext)
                    o = ev(ob + ext)
                    if mm > o:
                        win += 2
                    elif mm == o:
                        win += 1
                    cnt += 1
                rows.append((hs, win / (2.0 * k), w))
        rows.sort(reverse=True)
        # keep the cost model up to date: milliseconds per evaluation on this machine
        used = max(1, len(cands)) * (1 if nb >= 5 else (k + 1 if nb == 4 else 2 * k + 1))
        obs = (time.perf_counter() - t0) * 1000.0 / used
        cur = self.ms_eval
        if obs > 5.0 * cur:
            obs = 5.0 * cur
        if obs > 0.0:
            self.ms_eval = 0.8 * cur + 0.2 * obs
        return rows

    def _pre_bounds(self):
        """Soft limits on his starting-hand strength from his pre-flop action:
        hands below lo_thr get weight lo_w, hands from hi_thr up get weight hi_w."""
        lo_thr = 0.0
        lo_w = 1.0
        hi_thr = 2.0
        hi_w = 1.0
        if self.h_opp_reraised:
            lo_thr = _sq(self._est(self.pfv, 0.12, 8.0))
            lo_w = 0.25
        elif self.h_opp_raised:
            lo_thr = _sq(self._est(self.pf, 0.35, 5.0))
            lo_w = 0.25
        elif self.h_opp_called is not None:
            lo_thr = _sq(1.0 - self._est(self.pfb[self.h_opp_called], 0.30, 6.0))
            lo_w = 0.3
        elif self.h_opp_passive:
            f = self._est(self.pf, 0.35, 5.0)
            if f > 0.12:
                hi_thr = _sq(f)
                hi_w = 0.45
        return lo_thr, lo_w, hi_thr, hi_w

    @staticmethod
    def _calibrate():
        cards = [0, 5, 10, 15, 20, 25, 30]
        best = 1.0
        for _ in range(3):
            t = time.perf_counter()
            for _ in range(150):
                _ev(cards)
            dt = (time.perf_counter() - t) * 1000.0 / 150.0
            if dt < best:
                best = dt
        return max(0.0003, best * 1.5)

    def _budget(self, level):
        """How many hand evaluations one decision may spend (about 3 ms, 1 ms if short)."""
        target = 2.5 if level >= 2 else 1.0
        b = int(target / max(1e-5, self.ms_eval))
        if b < 300:
            b = 300
        if b > 8000:
            b = 8000
        return b

    def _postflop(self, st, hole, board, market, known, opp_pick, level):
        nb = len(board)
        legal = st["legal"]
        pot = st.get("pot", 0)
        to_call = st.get("to_call", 0)
        my_bet = st.get("my_street_bet", 0)
        opp_bet = st.get("opp_street_bet", 0)
        can_raise = "raise" in legal
        lo = st.get("min_raise", 0)
        hi = st.get("max_raise", 0)
        river = nb >= 5

        rows = self.h_cache.get(nb)
        if rows is None:
            if self.variant == "seesaw" and nb < 5:
                rows = self._build_rows_seesaw(hole, board, level)
            elif self.variant == "seesaw":
                raw = self.h_cache.get("raw5")
                if raw is None:
                    raw = self._build_rows(hole, board, market, known, opp_pick, level)
                    self.h_cache["raw5"] = raw
                rows = self._seesaw_rows(raw, st.get("my_side") or "high")
            else:
                rows = self._build_rows(hole, board, market, known, opp_pick, level)
            self.h_cache[nb] = rows

        if self.variant == "seesaw" and nb < 5:
            return self._seesaw_early(st, rows)

        if to_call <= 0:
            # check or bet: compare the expected value of a few bet sizes with a check
            e_all = _range_eq(rows, 1.0, 1.0)
            best = None
            best_ev = e_all * pot + 0.03 * pot
            fracs = (0.5, 1.0, 2.0, 0.0)
            if self.variant == "seesaw":
                fracs = (0.5, 1.0, 0.0) if e_all >= 0.85 else (0.5, 1.0)
            if can_raise and pot > 0:
                seen = set()
                for frac in fracs:
                    amt = hi if frac == 0.0 else my_bet + int(round(frac * pot))
                    if amt < lo:
                        amt = lo
                    if amt > hi:
                        amt = hi
                    if amt in seen:
                        continue
                    seen.add(amt)
                    b = amt - my_bet
                    if b <= 0:
                        continue
                    fold = self._fold_est(b / float(pot))
                    cont = 1.0 - fold
                    e_c = _range_eq(rows, cont, 0.0)
                    val = fold * pot + cont * (e_c * (pot + 2 * b) - b)
                    if val > best_ev:
                        best_ev = val
                        best = amt
            if best is not None:
                return {"action": "raise", "amount": best}
            return {"action": "check"}

        # facing a bet: equity against the part of his range that bets like this
        price = to_call / float(pot + to_call)
        if my_bet > 0:
            f = self._est(self.vb, 0.12, 8.0)
        else:
            f = self._est(self.cb, 0.38, 6.0)
        before = pot - opp_bet - my_bet
        ratio = (opp_bet - my_bet) / float(max(1, before + 2 * my_bet))
        if ratio > 1.3:
            f *= 0.75
        if ratio > 3.0:
            f *= 0.75
        f = max(0.04, min(1.0, f))
        e_b = _range_eq(rows, f, 0.15)
        margin = 0.02 if river else 0.03
        if e_b < price + margin:
            return {"action": "fold"}
        if can_raise:
            e_r = _range_eq(rows, f * 0.5, 0.0)
            if e_r >= 0.62:
                target = opp_bet + int(0.8 * (pot + to_call))
                if target >= 0.55 * hi:
                    target = hi
                return {"action": "raise", "amount": target}
        return {"action": "call"}

    def _seesaw_early(self, st, rows):
        """Flop and turn in the seesaw round.  The effective equity already counts a split
        as half a win.  Hands in the middle lose a showdown either way, so no big bets and
        no bluffs before the river: bet only hands that win at one end, call by price."""
        legal = st["legal"]
        pot = st.get("pot", 0)
        to_call = st.get("to_call", 0)
        my_bet = st.get("my_street_bet", 0)
        opp_bet = st.get("opp_street_bet", 0)
        can_raise = "raise" in legal
        hi = st.get("max_raise", 0)
        e = _range_eq(rows, 1.0, 1.0)
        if to_call <= 0:
            if can_raise and e >= 0.62:
                frac = 0.6 if e < 0.72 else 1.0
                return {"action": "raise", "amount": my_bet + max(2, int(round(frac * pot)))}
            return {"action": "check"}
        price = to_call / float(pot + to_call)
        if e < price + 0.02:
            return {"action": "fold"}
        if can_raise and e >= 0.74:
            target = opp_bet + int(0.8 * (pot + to_call))
            if target >= 0.6 * hi:
                target = hi
            return {"action": "raise", "amount": target}
        return {"action": "call"}

    def _cheap(self, st, hole, board):
        """No simulation: decide on the made hand only (used when time is short)."""
        legal = st["legal"]
        to_call = st.get("to_call", 0)
        pot = st.get("pot", 0)
        cat = _ev(hole + board) >> 20
        bcat = _ev(board) >> 20
        if to_call <= 0:
            if cat >= 2 and cat > bcat and "raise" in legal:
                return {"action": "raise",
                        "amount": st.get("my_street_bet", 0) + max(2, pot // 2)}
            return {"action": "check"}
        price = to_call / float(pot + to_call)
        if cat > bcat and (cat >= 3 or (cat == 2 and price < 0.4) or (cat == 1 and price < 0.26)):
            return {"action": "call"}
        return {"action": "fold"}
