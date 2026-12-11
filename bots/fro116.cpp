// Port of Kundan Chintamaneni's winning bot of MIT Pokerbots 2017 (discard hold'em), github.com/Fro116/Pokerbots,
// player/javabot_1/src/pokerbots/player/Player.java. The repository has no licence: private use only.
//
// The strategy is a CFR solution over an abstraction: 169 preflop hands, 100 flop/turn/river buckets, bets of 66% pot
// or all-in, raises of 100% pot (preflop 1.67x / 2.38x) or all-in, at most two actions per player and street. Off-tree
// opponent actions are mapped to the abstraction with the randomized translation from Player.java. Discards follow
// precomputed tables (flop, turn). The data (third_party/fro116/data.zip, ~250 MB unpacked) is unpacked to data/fro116.
//
// Faithfulness: the logic follows Player.java line by line, including its quirks: the NEWHAND blind bookkeeping always
// assumes we are the big blind (a Java string comparison with ==), the turn key uses the highest board card after
// canonicalization as the "end" card, the integer division in the preflop all-in exploit, and the action thresholds.
// Deliberate differences: the engine's protocol is replaced by pokerarena observations (events are translated to the
// MIT 2017 words: DEAL, BET/RAISE, CHECK/CALL, FOLD, DISCARD), and a hand-strength lookup that is missing raises an
// exception (the Java bot would crash; here the arena counts an error and plays the fallback action).
#include <algorithm>
#include <atomic>
#include <cstdlib>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <mutex>
#include <random>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <vector>

#include "../game.hpp"
#include "common.hpp"

namespace {

struct JCard {  // Player.java's Card: rank 0..12 ('2'..'A'), suit 0..3 ('c','d','h','s'), hand 0 = hole, 1 = board
    int rank, suit, hand;
};

std::string jstr(const JCard& c) { return {"23456789TJQKA"[c.rank], "cdhs"[c.suit]}; }
JCard jcard(Card c, int hand) { return {rank_of(c), suit_of(c), hand}; }

// Player.translate: suit-isomorphic canonical order (Java's Collections.sort is stable; its comparators only ever
// answer "less" or "equal", which a stable sort reads as a correct strict ordering).
void translate(std::vector<JCard>& cs) {
    auto by_rank = [](const JCard& a, const JCard& b) { return a.rank < b.rank; };
    auto by_hand = [](const JCard& a, const JCard& b) { return a.hand < b.hand; };
    auto by_suit = [](const JCard& a, const JCard& b) { return a.suit < b.suit; };
    std::stable_sort(cs.begin(), cs.end(), by_rank);
    std::stable_sort(cs.begin(), cs.end(), by_hand);
    int map[4] = {-1, -1, -1, -1}, open = 0;
    for (auto& c : cs) {
        if (map[c.suit] < 0) map[c.suit] = open++;
        c.suit = map[c.suit];
    }
    std::stable_sort(cs.begin(), cs.end(), by_suit);
    std::stable_sort(cs.begin(), cs.end(), by_rank);
    std::stable_sort(cs.begin(), cs.end(), by_hand);
}

std::string cardset(const std::vector<JCard>& cs) {
    std::string s;
    for (auto& c : cs) s += jstr(c);
    return s;
}

// ---- data (loaded once per process, read-only afterwards) -------------------------------------------------------
struct Data {
    std::unordered_map<std::string, std::string> sets;  // info set -> "A_B_C p1 p2 p3"
    std::unordered_map<std::string, int> flop_colex;      // canonical hand+flop -> row
    std::vector<int> flop_buckets, flop_discards;
    std::vector<std::string> turn_data;
    std::vector<std::vector<double>> river_centers;
    std::vector<std::vector<std::pair<Card, Card>>> ranges;  // the 8 river ranges, as card pairs
};

std::vector<std::pair<Card, Card>> parse_range(const std::string& spec) {
    auto r = [](char ch) { return int(std::string("23456789TJQKA").find(ch)); };
    std::vector<std::pair<Card, Card>> out;
    size_t i = 0;
    while (i < spec.size()) {
        size_t j = spec.find(',', i);
        if (j == std::string::npos) j = spec.size();
        std::string t = spec.substr(i, j - i);
        i = j + 1;
        int a = r(t[0]), b = r(t[1]);
        if (a == b) {
            for (int s1 = 0; s1 < 4; ++s1)
                for (int s2 = s1 + 1; s2 < 4; ++s2) out.push_back({make_card(a, s1), make_card(a, s2)});
        } else if (t.size() > 2 && t[2] == 's') {
            for (int s = 0; s < 4; ++s) out.push_back({make_card(a, s), make_card(b, s)});
        } else {
            for (int s1 = 0; s1 < 4; ++s1)
                for (int s2 = 0; s2 < 4; ++s2)
                    if (s1 != s2) out.push_back({make_card(a, s1), make_card(b, s2)});
        }
    }
    return out;
}

const Data& data() {
    static Data d;
    static std::once_flag once;
    std::call_once(once, [] {
        const std::string dir = "data/fro116/";
        auto open = [&](const std::string& f) {
            std::ifstream in(dir + f);
            if (!in) throw std::runtime_error("fro116: missing " + dir + f + " (run make, which unpacks third_party/fro116/data.zip)");
            return in;
        };
        std::string line;
        {
            auto in = open("results.txt");
            while (std::getline(in, line)) {
                if (!line.empty() && line.back() == '\r') line.pop_back();
                auto k = line.find(':');
                if (k != std::string::npos) d.sets[line.substr(0, k)] = line.substr(k + 1);  // later entries win
                if (line == "REGRETS" || line == "regrets") break;
            }
        }
        {
            auto in = open("FlopHands.txt");
            int i = 0;
            d.flop_colex.reserve(1400000);
            while (std::getline(in, line)) {
                if (!line.empty() && line.back() == '\r') line.pop_back();
                d.flop_colex.emplace(line, i++);
            }
        }
        for (auto [f, v] : {std::pair<const char*, std::vector<int>*>{"FlopBucketsEncoded.txt", &d.flop_buckets},
                            {"FlopDiscardsEncoded.txt", &d.flop_discards}}) {
            auto in = open(f);
            while (std::getline(in, line)) v->push_back(std::stoi(line));
        }
        {
            auto in = open("RiverCenters.txt");
            while (std::getline(in, line)) {
                std::vector<double> p;
                size_t i = 0;
                while (i < line.size()) {
                    size_t j = line.find('\t', i);
                    if (j == std::string::npos) j = line.size();
                    if (j > i) p.push_back(std::stod(line.substr(i, j - i)));
                    i = j + 1;
                }
                d.river_centers.push_back(p);
            }
        }
        {
            auto in = open("TurnDataEncoded.txt");
            d.turn_data.reserve(1361802);
            while (std::getline(in, line)) {
                if (!line.empty() && line.back() == '\r') line.pop_back();
                d.turn_data.push_back(line);
            }
        }
        for (const char* spec : {
                 "23s,24s,25s,26s,27s,34s,35s,36s,37s,45s,46s,32o,43o,42o,54o,53o,52o,65o,64o,63o,62o,74o,73o,72o,83o,82o",
                 "28s,29s,2Ts,38s,39s,47s,48s,49s,75o,85o,84o,95o,94o,93o,92o,T5o,T4o,T3o,T2o,J3o,J2o",
                 "3Ts,4Ts,56s,57s,58s,59s,5Ts,67s,68s,69s,6Ts,78s,79s,89s,67o,68o,69o,6To,78o,79o,7To,89o,8To",
                 "22,J2s,J3s,J4s,J5s,J6s,Q2s,Q3s,Q4s,Q5s,K2s,J4o,J5o,J6o,J7o,Q2o,Q3o,Q4o,Q5o,Q6o,Q7o,K2o,K3o,K4o",
                 "6Qs,7Ts,7Js,7Qs,8Ts,8Js,8Qs,9Ts,9Js,9Qs,TJs,T9o,J8o,J9o,JTo,Q8o,Q9o,QTo,QJo",
                 "33,44,55,K3s,K4s,K5s,K6s,K7s,K8s,A2s,A3s,A4s,A5s,A6s,K5o,K6o,K7o,K8o,K9o,A2o,A3o,A4o,A5o,A6o,A7o,A8o",
                 "66,77,QTs,QJs,K9s,KTs,KJs,KQs,A7s,A8s,A9s,ATs,AJs,AQs,AKs,KTo,KJo,KQo,A9o,ATo,AJo,AQo,AKo",
                 "88,99,TT,JJ,QQ,KK,AA"})
            d.ranges.push_back(parse_range(spec));
    });
    return d;
}

// Exact river equity of `hand` against a range (pbots_calc with a full board enumerates; ties count half).
double river_equity(const std::vector<Card>& hand, const std::vector<Card>& board, const std::vector<Card>& dead,
                     const std::vector<std::pair<Card, Card>>& range) {
    bool used[52] = {};
    for (Card c : hand) used[c] = true;
    for (Card c : board) used[c] = true;
    for (Card c : dead) used[c] = true;
    Card mine[7], theirs[7];
    int m = 0;
    for (Card c : hand) mine[m++] = c;
    for (Card c : board) mine[m++] = c;
    const uint32_t me = evaluate(mine, m, false);
    double score = 0;
    int n = 0;
    for (auto [a, b] : range) {
        if (used[a] || used[b]) continue;
        int t = 0;
        theirs[t++] = a;
        theirs[t++] = b;
        for (Card c : board) theirs[t++] = c;
        const uint32_t v = evaluate(theirs, t, false);
        score += me > v ? 1.0 : me == v ? 0.5 : 0.0;
        ++n;
    }
    return n ? score / n : 0.5;
}

// Diagnostics: FRO116_STATS=1 prints how many strategy lookups missed (off-tree states the Java bot also answers
// with its error path) when the process ends.
struct Stats {
    std::atomic<long> lookups{0}, misses{0};
    ~Stats() {
        if (std::getenv("FRO116_STATS"))
            std::fprintf(stderr, "fro116: %ld strategy lookups, %ld missed (%.2f%%)\n", lookups.load(), misses.load(),
                         lookups ? 100.0 * misses / lookups : 0.0);
    }
} stats;

class Fro116Bot : public Bot {
public:
    void new_match(int, uint64_t seed) override {
        rng.seed(seed);
        data();  // load now, not inside a timed decision
        hands_played = 0;
        rolling.clear();
        rolling_allin = 0;
        preflop_alliner = false;
    }
    bool handles_draw() const override { return true; }

    void hand_start(int s) override {  // NEWHAND (with Player.java's blind bookkeeping, see the file comment)
        seat = s;
        our_round = our_total = 2;
        opp_round = opp_total = 1;
        hand_history.clear();
        round_history.clear();
        turn = 0;
        discard_state = false;
        fake_check = fake_call = false;
        counted_preflop = false;
        seen = 0;
    }

    void hand_end(const Observation&, const std::vector<int>&) override {  // HANDOVER
        if (!counted_preflop) rolling.push_back(false);
        ++hands_played;
        if (hands_played >= 100 && !rolling.empty()) {
            if (rolling.front()) --rolling_allin;
            rolling.erase(rolling.begin());
        }
        preflop_alliner = rolling_allin / 100.0 >= 0.40;
    }

    Action act(const Observation& o) override {
        if (o.num_players != 2) throw std::runtime_error("fro116 plays heads-up only");
        update_history(o);
        hand = o.hole;
        board = o.board;
        dead = o.mucked;
        std::string move = determine_move();
        move = process_move(move, o);
        return make_move(move, o);
    }

private:
    std::mt19937_64 rng;
    double rnd() { return std::uniform_real_distribution<double>(0, 1)(rng); }

    int seat = 0, turn = 0, our_round = 0, our_total = 0, opp_round = 0, opp_total = 0;
    bool discard_state = false, fake_check = false, fake_call = false, counted_preflop = false;
    std::vector<std::string> hand_history, round_history;
    std::vector<Card> hand, board, dead;
    size_t seen = 0;  // events of o.history already processed
    static constexpr int starting_stack = 200;
    int hands_played = 0, rolling_allin = 0;
    std::vector<bool> rolling;
    bool preflop_alliner = false;

    void push(const char* a) {
        hand_history.push_back(a);
        round_history.push_back(a);
    }

    void deal() {  // DEAL:FLOP/TURN/RIVER
        round_history.clear();
        our_round = opp_round = 0;
        ++turn;
        if (turn == 1 || turn == 2) discard_state = true;
    }

    void update_history(const Observation& o) {
        for (; seen < o.history.size(); ++seen) {
            const Event& e = o.history[seen];
            while (turn < e.round) deal();
            const bool ours = e.seat == seat;
            const Action& a = e.action;
            if (a.type == ActType::Custom) {  // DRAW: a DISCARD or a CHECK in the discard state; both read as DCHECK
                if (a.id == DRAW) interpret_dcheck();
                continue;
            }
            if (a.type == ActType::Fold) {
                push("FOLD");
            } else if (a.type == ActType::Call) {
                if (a.amount == 0) {  // CHECK
                    if (discard_state) interpret_dcheck();
                    else push("CHECK");
                } else {
                    on_call();
                }
            } else {  // Raise: BET if nothing was bet yet this street (post-flop), else RAISE
                if (e.round > 0 && our_round == 0 && opp_round == 0) on_bet(a.amount, ours);
                else on_raise(a.amount, ours);
            }
        }
        while (turn < o.round) deal();
    }

    void on_call() {
        int amount = std::max(our_round, opp_round);
        our_total += amount - our_round;
        opp_total += amount - opp_round;
        our_round = opp_round = amount;
        if (fake_check) {
            bool checked_down = false;
            if (round_history.size() >= 2) {
                auto& last = round_history[round_history.size() - 1];
                auto& prelast = round_history[round_history.size() - 2];
                checked_down = last == "CHECK" && prelast == "CHECK";
            }
            if (!checked_down) push("CHECK");
            fake_check = false;
        } else if (fake_call) {
            fake_call = false;
        } else {
            push("CALL");
        }
    }

    void on_raise(int amount, bool ours) {
        const int lastpot = our_total + opp_total;
        const double perc = double(amount - (ours ? our_round : opp_round)) / lastpot;
        double standard = 1.0;
        if (turn == 0) {
            standard = 1.67;
            if (!round_history.empty() && round_history.back() == "RAISE167") standard = 2.38;
        }
        if (out_of_book()) {
            double a = std::abs(our_round - opp_round) / double(lastpot);
            double b = ((starting_stack - opp_total) - opp_round) / double(lastpot);
            double f = (b - perc) * (1 + a) / ((b - a) * (1 + perc));
            if (rnd() < f) {
                fake_call = true;
                push("CALL");
            } else {
                interpret_allin();
            }
        } else if (perc <= standard) {
            double a = std::abs(our_round - opp_round) / double(lastpot), b = standard;
            double f = (b - perc) * (1 + a) / ((b - a) * (1 + perc));
            if (!ours && rnd() < f && !(perc >= 0.75)) {
                fake_call = true;
                push("CALL");
            } else if (fake_check) {
                push("BET066");
                fake_check = false;
            } else {
                interpret_raise();
            }
        } else {
            double a = standard, b = ((starting_stack - opp_total) - opp_round) / double(lastpot);
            double f = (b - perc) * (1 + a) / ((b - a) * (1 + perc));
            if (rnd() < f || ours || amount < 10 || perc <= 1.25) {
                if (fake_check) {
                    push("BET066");
                    fake_check = false;
                } else {
                    interpret_raise();
                }
            } else {
                interpret_allin();
            }
        }
        if (ours) {
            our_total += amount - our_round;
            our_round = amount;
        } else {
            opp_total += amount - opp_round;
            opp_round = amount;
        }
    }

    void on_bet(int amount, bool ours) {
        const int lastpot = our_total + opp_total;
        const double perc = double(amount - (ours ? our_round : opp_round)) / lastpot;
        if (perc <= 0.66) {
            double a = 0, b = 0.66;
            double f = (b - perc) * (1 + a) / ((b - a) * (1 + perc));
            if (rnd() < f && !ours && !(perc >= 0.45)) {
                fake_check = true;
                push("CHECK");
            } else {
                push("BET066");
            }
        } else {
            double a = 0.66, b = ((starting_stack - opp_total) - opp_round) / double(lastpot);
            double f = (b - perc) * (1 + a) / ((b - a) * (1 + perc));
            if (rnd() < f || ours || perc < 0.80) push("BET066");
            else interpret_allin();
        }
        if (ours) {
            our_total += amount - our_round;
            our_round = amount;
        } else {
            opp_total += amount - opp_round;
            opp_round = amount;
        }
    }

    void interpret_raise() {
        if (turn == 0) {
            if (round_history.empty()) push("RAISE167");
            else if (round_history.size() == 1) {
                if (round_history[0] == "RAISE167") push("RAISE238");
                else if (round_history[0] == "CALL") push("RAISE167");
            }
        } else {
            push("RAISE100");
        }
    }

    bool out_of_book() const {
        if (turn == 0) return round_history.size() >= 2;
        if (!round_history.empty()) {
            auto& last = round_history.back();
            return last.rfind("RAISE", 0) == 0 && last != "RAISE99999";
        }
        return false;
    }

    void interpret_dcheck() {
        push("DCHECK");
        if (round_history.size() == 2) discard_state = false;
    }

    void interpret_allin() {
        if (turn == 0) {
            if (hand_history.size() <= 1) {
                ++rolling_allin;
                rolling.push_back(true);
                counted_preflop = true;
            }
            hand_history.clear();
            round_history.clear();
        } else if (turn == 3) {
            while (!round_history.empty()) {
                round_history.pop_back();
                hand_history.pop_back();
            }
        } else {
            while (!hand_history.empty() && hand_history.back() != "DCHECK") {
                hand_history.pop_back();
                if (!round_history.empty()) round_history.pop_back();
            }
        }
        push("RAISE99999");
    }

    std::vector<JCard> cards() const {
        std::vector<JCard> cs;
        for (Card c : hand) cs.push_back(jcard(c, 0));
        for (Card c : board) cs.push_back(jcard(c, 1));
        translate(cs);
        return cs;
    }

    int colex(const std::string& k) const {
        auto it = data().flop_colex.find(k);
        if (it == data().flop_colex.end()) throw std::runtime_error("fro116: flop hand " + k + " not in the table");
        return it->second;
    }

    std::string key() const {
        const Data& d = data();
        std::vector<JCard> cs = cards();
        std::string k;
        if (board.empty()) {
            k = cardset(cs);
        } else if (board.size() == 3) {
            k = std::to_string(d.flop_buckets.at(colex(cardset(cs))));
        } else if (board.size() == 4) {
            JCard end = cs.back();
            cs.pop_back();
            translate(cs);
            const std::string& row = d.turn_data.at(colex(cardset(cs)));
            size_t col = 3 * (4 * end.rank + end.suit);
            if (row.at(col) != '0') k += row[col];
            k += row.at(col + 1);
        } else if (board.size() == 5) {
            std::vector<double> p;
            for (auto& r : d.ranges) p.push_back(river_equity(hand, board, dead, r));
            double best = 1e300;
            int bucket = 0;
            for (size_t i = 0; i < d.river_centers.size(); ++i) {
                double dist = 0;
                for (size_t j = 0; j < p.size() && j < d.river_centers[i].size(); ++j)
                    dist += (p[j] - d.river_centers[i][j]) * (p[j] - d.river_centers[i][j]);
                if (dist < best) {
                    best = dist;
                    bucket = int(i);
                }
            }
            k = std::to_string(bucket);
        }
        for (auto& s : hand_history) k += "_" + s;
        return k;
    }

    std::string determine_move() {
        const std::string k = key();
        auto it = data().sets.find(k);
        ++stats.lookups;
        if (it == data().sets.end()) {
            ++stats.misses;
            if (std::getenv("FRO116_STATS") && stats.misses < 15) std::fprintf(stderr, "fro116 miss: %s\n", k.c_str());
            return "ERROR";
        }
        const std::string& val = it->second;
        std::vector<std::string> words;
        {
            size_t i = 0;
            while (i <= val.size()) {
                size_t j = val.find(' ', i);
                if (j == std::string::npos) j = val.size();
                words.push_back(val.substr(i, j - i));
                i = j + 1;
            }
        }
        std::vector<std::string> actions;
        {
            size_t i = 0;
            const std::string& w = words[0];
            while (i <= w.size()) {
                size_t j = w.find('_', i);
                if (j == std::string::npos) j = w.size();
                actions.push_back(w.substr(i, j - i));
                i = j + 1;
            }
        }
        std::vector<double> probs;
        double total = 0;
        for (size_t i = 1; i < words.size(); ++i) {
            if (words[i].empty()) continue;
            double v = std::stod(words[i]);
            total += v;
            probs.push_back(v);
        }
        double threshold = turn == 0 ? 0.15 : turn == 1 ? 0.20 : 0.25;
        if (preflop_alliner && !round_history.empty() && round_history.back() == "RAISE99999" && probs.size() >= 2) {
            double effect = 0.10;
            if (rolling_allin / 100 >= 0.60) effect = 0.15;  // integer division, as in Player.java
            probs[0] += effect * total;
            probs[1] -= effect * total;
            if (probs[1] < 0) {
                probs[1] = 0;
                total = probs[0];
            }
        }
        double new_total = total;
        for (auto& v : probs)
            if (v / total < threshold) {
                new_total -= v;
                v = 0;
            }
        double r = rnd(), counter = 0;
        for (size_t i = 0; i < probs.size() && i < actions.size(); ++i) {
            counter += probs[i] / new_total;
            if (r < counter) return actions[i];
        }
        return actions.back();
    }

    std::string process_move(std::string move, const Observation& o) {
        if (preflop_alliner && move == "RAISE167") move = hand_history.empty() ? "CALL" : "RAISE100";
        if (fake_check) {
            if (move.rfind("BET", 0) == 0) move = "RAISE" + move.substr(3);
            else if (move == "CHECK") move = "CALL";
        }
        if (fake_call) {
            if (round_history.size() >= 2) {
                std::string last = round_history[round_history.size() - 1], prelast = round_history[round_history.size() - 2];
                if (last.rfind("RAISE", 0) == 0 && prelast.rfind("RAISE", 0) == 0 && turn > 0) {
                    round_history.pop_back();
                    round_history.pop_back();
                    std::string pre = determine_move();
                    move = pre == "RAISE" ? "CALL" : "FOLD";
                    round_history.push_back(prelast);
                    round_history.push_back(last);
                } else {
                    move = "CALL";
                }
            } else {
                move = "CALL";
            }
        }
        if (move == "CALL" && !hand_history.empty() && hand_history.back() == "RAISE99999") move = "RAISE99999";
        if (o.find(ActType::Custom, DRAW)) move = "DCHECK";
        return move;
    }

    Action make_move(const std::string& move, const Observation& o) {
        if (o.find(ActType::Custom, DRAW)) return {ActType::Custom, draw_choice(), DRAW};
        auto r = o.find(ActType::Raise);
        if (move.rfind("RAISE", 0) == 0 && r) {
            double perc = std::stod(move.substr(5));
            int amount = int(std::floor(o.pot * perc / 100)) + our_round;
            return {ActType::Raise, std::clamp(amount, r->min, r->max)};
        }
        if (move.rfind("BET", 0) == 0 && r) {
            double perc = std::stod(move.substr(3));
            int amount = int(std::lround(o.pot * perc / 100)) + our_round;
            return {ActType::Raise, std::clamp(amount, r->min, r->max)};
        }
        if (move == "CALL" && o.find(ActType::Call)) return {ActType::Call};
        if (move == "FOLD" && o.find(ActType::Fold)) return {ActType::Fold};
        if (move == "CHECK" && o.to_call() == 0 && o.find(ActType::Call)) return {ActType::Call};
        // Player.java's error path: check if possible, else call (FOLD/CHECK that are not legal land here too).
        if (move == "CHECK" || move == "FOLD") return o.find(ActType::Fold) ? Action{ActType::Fold} : Action{ActType::Call};
        return {ActType::Call};
    }

    int draw_choice() const {  // 0 keep; 1 swap the lower card; 2 the higher (by rank; ties: first in hand order)
        const Data& d = data();
        std::vector<JCard> cs = cards();
        int discard = 0;
        if (turn == 1) {
            discard = d.flop_discards.at(colex(cardset(cs)));
        } else if (turn == 2) {
            JCard end = cs.back();
            cs.pop_back();
            translate(cs);
            const std::string& row = d.turn_data.at(colex(cardset(cs)));
            char v = row.at(3 * (4 * end.rank + end.suit) + 2);
            discard = v == 'L' ? 1 : v == 'R' ? 2 : 0;
        }
        if (discard == 0) return 0;
        std::vector<int> idx = {0, 1};
        std::stable_sort(idx.begin(), idx.end(), [&](int a, int b) { return rank_of(hand[a]) < rank_of(hand[b]); });
        return idx[discard - 1] + 1;
    }
};

const bool registered = [] {
    bot_registry()["fro116"] = [] { return std::make_unique<Fro116Bot>(); };
    return true;
}();

}  // namespace
