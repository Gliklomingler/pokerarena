// Tournament driver.
//   Formats: hu (heads-up duplicate matches) | sng (8-max sit-and-go tables, points by place).
//   Modes:   round robin (default) | --hero NAME vs field | --compare A,B (paired: A and B on identical deals).
#include <algorithm>
#include <array>
#include <atomic>
#include <cinttypes>
#include <cstdio>
#include <mutex>
#include <sstream>
#include <thread>

#include "arena.hpp"
#include "bots/modular.hpp"

namespace {

struct Options {
    std::vector<std::string> bots;  // empty = all registered
    std::string hero, variant = "nlhe", format = "hu", csv;
    std::vector<std::string> compare;
    std::vector<std::pair<std::string, std::string>> param_bots;  // --param-bot NAME=FILE
    int deals = 500, threads = int(std::thread::hardware_concurrency()), rotations = 0, tables = 200;
    double minutes = 0;
    uint64_t seed = 1;
    Memory memory = Memory::Match;
    int hu_stack = 400;
    bool hu_stack_set = false;      // --hu-stack given (else a variant's own stack, e.g. discard17's 200, is kept)
    int shard = 0, shards = 1;      // --shard K/N: play only round-robin pairings with index % N == K
    SngConfig sng;
    // Contest budget assumptions (heads-up round robin, see README).
    int teams = 100, contest_hands = 1000;
    double cores = 48, hours = 1, efficiency = 0.5, slowdown = 1.7, decision_ms = 1.0;
};

std::vector<std::string> split(const std::string& s) {
    std::vector<std::string> out;
    std::stringstream ss(s);
    for (std::string t; std::getline(ss, t, ',');) if (!t.empty()) out.push_back(t);
    return out;
}

void usage() {
    std::puts(
        "usage: arena [--variant nlhe|shortdeck|bounty|auction|toss|exposed|discard17] [--format hu|sng]\n"
        "             [--bots a,b,c] [--hero NAME | --compare A,B] [--minutes M] [--threads T] [--seed S]\n"
        "             [--memory match|hand] [--csv PREFIX] [--param-bot NAME=FILE]... [--list]\n"
        "  --param-bot NAME=FILE  register a modular bot with parameters from FILE (see params/)\n"
        "  hu:  [--deals N] deals per job, each played twice with seats swapped (default 500); [--hu-stack 400]\n"
        "  sng: [--tables N] tournament seeds (default 200); [--rotations R] seatings per seed (default players)\n"
        "       [--players 8] [--stack 2000] [--sb 10] [--level-hands 25] [--blind-growth 1.5] [--hand-cap 200]\n"
        "       [--payouts 50,30,20] [--decision-ms 1.0]\n"
        "  --shard K/N  round robin split across N machines: play only pairings with index % N == K (merge with\n"
        "               tools/merge_shards.py)\n"
        "  --minutes M  after one full pass, keep starting new jobs until M minutes have passed (deals/tables = batch size)\n"
        "  budget (hu): [--teams 100] [--cores 48] [--hours 1] [--efficiency 0.5] [--contest-hands 1000] [--slowdown 1.7]");
}

Options parse(int argc, char** argv) {
    Options o;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        auto next = [&]() -> std::string {
            if (i + 1 >= argc) { usage(); std::exit(1); }
            return argv[++i];
        };
        if (a == "--hero") o.hero = next();
        else if (a == "--bots") o.bots = split(next());
        else if (a == "--compare") o.compare = split(next());
        else if (a == "--param-bot") {
            std::string v = next();
            auto eq = v.find('=');
            if (eq == std::string::npos) { std::fprintf(stderr, "--param-bot needs NAME=FILE\n"); std::exit(1); }
            o.param_bots.push_back({v.substr(0, eq), v.substr(eq + 1)});
        }
        else if (a == "--variant") o.variant = next();
        else if (a == "--format") o.format = next();
        else if (a == "--deals") o.deals = std::stoi(next());
        else if (a == "--tables") o.tables = std::stoi(next());
        else if (a == "--rotations") o.rotations = std::stoi(next());
        else if (a == "--minutes") o.minutes = std::stod(next());
        else if (a == "--threads") o.threads = std::stoi(next());
        else if (a == "--seed") o.seed = std::stoull(next());
        else if (a == "--memory") o.memory = next() == "hand" ? Memory::Hand : Memory::Match;
        else if (a == "--csv") o.csv = next();
        else if (a == "--hu-stack") { o.hu_stack = std::stoi(next()); o.hu_stack_set = true; }
        else if (a == "--shard") {
            std::string v = next();
            auto sl = v.find('/');
            if (sl == std::string::npos) { std::fprintf(stderr, "--shard needs K/N\n"); std::exit(1); }
            o.shard = std::stoi(v.substr(0, sl));
            o.shards = std::stoi(v.substr(sl + 1));
        }
        else if (a == "--players") o.sng.players = std::stoi(next());
        else if (a == "--stack") o.sng.stack = std::stoi(next());
        else if (a == "--sb") o.sng.small_blind = std::stoi(next());
        else if (a == "--level-hands") o.sng.level_hands = std::stoi(next());
        else if (a == "--blind-growth") o.sng.blind_growth = std::stod(next());
        else if (a == "--hand-cap") o.sng.hand_cap = std::stoi(next());
        else if (a == "--payouts") { o.sng.payouts.clear(); for (auto& s : split(next())) o.sng.payouts.push_back(std::stod(s)); }
        else if (a == "--decision-ms") o.decision_ms = std::stod(next());
        else if (a == "--teams") o.teams = std::stoi(next());
        else if (a == "--cores") o.cores = std::stod(next());
        else if (a == "--hours") o.hours = std::stod(next());
        else if (a == "--efficiency") o.efficiency = std::stod(next());
        else if (a == "--contest-hands") o.contest_hands = std::stoi(next());
        else if (a == "--slowdown") o.slowdown = std::stod(next());
        else if (a == "--print-params") {  // full parameter set (defaults + FILE, or "default"), then exit
            ModParams p;
            std::string f = next(), err;
            if (f != "default" && !load_mod_params(f, p, err)) { std::fprintf(stderr, "%s\n", err.c_str()); std::exit(1); }
            std::fputs(mod_params_to_string(p).c_str(), stdout);
            std::exit(0);
        } else if (a == "--list") {
            for (auto& [name, f] : bot_registry()) std::puts(name.c_str());
            std::exit(0);
        } else { usage(); std::exit(a == "--help" ? 0 : 1); }
    }
    if (o.threads < 1) o.threads = 1;
    if (o.rotations <= 0) o.rotations = o.sng.players;
    auto bad = [](const char* m) { std::fprintf(stderr, "invalid arguments: %s\n", m); std::exit(1); };
    if (o.deals < 1) bad("--deals must be >= 1");
    if (o.tables < 1) bad("--tables must be >= 1");
    if (o.minutes < 0) bad("--minutes must be >= 0");
    if (o.sng.players < 2 || o.sng.players > 9) bad("--players must be 2..9");
    if (o.rotations > o.sng.players) bad("--rotations must be <= --players (each rotation is a distinct seating)");
    if (o.sng.level_hands < 1) bad("--level-hands must be >= 1");
    if (o.sng.hand_cap < 1) bad("--hand-cap must be >= 1");
    if (o.sng.small_blind < 1 || o.sng.stack < 2 * o.sng.small_blind) bad("--sb must be >= 1 and --stack >= 2 * sb");
    if (o.sng.blind_growth < 1) bad("--blind-growth must be >= 1");
    if (o.sng.payouts.empty()) bad("--payouts needs at least one value");
    if (o.hu_stack < 4) bad("--hu-stack must be >= 4 (two big blinds)");
    if (o.shards < 1 || o.shard < 0 || o.shard >= o.shards) bad("--shard K/N needs 0 <= K < N");
    if (o.teams < 2 || o.contest_hands < 1 || o.cores <= 0 || o.hours <= 0 || o.efficiency <= 0 || o.slowdown <= 0)
        bad("budget options must be positive (--teams >= 2)");
    return o;
}

// Log-scale histogram of decision times (bounded memory for long runs).
struct Hist {
    static constexpr int B = 600;  // 10 bins per factor of ~1.26 from 0.01 us
    std::vector<int64_t> bins = std::vector<int64_t>(B, 0);
    double sum = 0;
    int64_t n = 0;
    static int bin(double us) { return std::clamp(int(std::log10(std::max(us, 0.01)) * 40 + 80), 0, B - 1); }
    static double value(int b) { return std::pow(10.0, (b + 0.5 - 80) / 40); }
    void add(double us) { ++bins[bin(us)]; sum += us; ++n; }
    double pct(double p) const {
        int64_t want = int64_t(p * double(n)), acc = 0;
        for (int b = 0; b < B; ++b) if ((acc += bins[b]) > want) return value(b);
        return 0;
    }
};

// Mean and variance of results, kept per stratum (opponent) so between-opponent spread is not counted as noise.
struct Acc {
    std::map<int, std::array<double, 3>> strata;  // stratum -> {n, sum, sumsq}
    void add(int stratum, double x) {
        auto& s = strata[stratum];
        s[0] += 1; s[1] += x; s[2] += x * x;
    }
    // Mean over strata (equal weight) and its standard error.
    std::pair<double, double> mean_se() const {
        double m = 0, v = 0;
        int k = 0;
        for (auto& [id, s] : strata) {
            double mean = s[1] / s[0];
            double var = s[0] > 1 ? std::max(0.0, (s[2] - s[0] * mean * mean) / (s[0] - 1)) : 0;  // no NaN from rounding
            m += mean; v += var / s[0]; ++k;
        }
        return k ? std::make_pair(m / k, std::sqrt(v) / k) : std::make_pair(0.0, 0.0);
    }
};

struct Totals {
    Acc acc;
    Hist hist;
    int64_t hands = 0, decisions = 0, illegal = 0, errors = 0;
    void merge(const BotStats& s, int stratum, double scale) {
        for (double r : s.results) acc.add(stratum, r * scale);
        for (float us : s.decision_us) hist.add(us);
        hands += s.hands; decisions += s.decisions; illegal += s.illegal; errors += s.errors;
    }
};

}  // namespace

int main(int argc, char** argv) {
    Options opt = parse(argc, argv);
    for (auto& [name, file] : opt.param_bots) {  // registered before any thread starts
        ModParams p;
        std::string err;
        if (!load_mod_params(file, p, err)) { std::fprintf(stderr, "%s\n", err.c_str()); return 1; }
        bot_registry()[name] = mod_bot_factory(p);
    }
    HoldemConfig base;
    if (!variant_config(opt.variant, base)) { std::fprintf(stderr, "unknown variant: %s\n", opt.variant.c_str()); return 1; }
    const bool sng = opt.format == "sng";
    if (!sng && opt.format != "hu") { std::fprintf(stderr, "unknown format: %s\n", opt.format.c_str()); return 1; }
    opt.sng.base = base;
    if (opt.hu_stack_set || base.stack == HoldemConfig{}.stack) base.stack = opt.hu_stack;

    if (opt.bots.empty()) for (auto& [name, f] : bot_registry()) opt.bots.push_back(name);
    auto add_bot = [&](const std::string& b) {
        if (std::find(opt.bots.begin(), opt.bots.end(), b) == opt.bots.end()) opt.bots.push_back(b);
    };
    if (!opt.hero.empty()) add_bot(opt.hero);
    for (auto& b : opt.compare) add_bot(b);
    for (auto& b : opt.bots)
        if (!bot_registry().count(b)) { std::fprintf(stderr, "unknown bot: %s (try --list)\n", b.c_str()); return 1; }
    if (!opt.compare.empty() && opt.compare.size() != 2) { std::fprintf(stderr, "--compare needs two bots\n"); return 1; }

    const int nb = int(opt.bots.size());
    auto idx = [&](const std::string& b) { return int(std::find(opt.bots.begin(), opt.bots.end(), b) - opt.bots.begin()); };
    const bool compare = !opt.compare.empty();
    const int A = compare ? idx(opt.compare[0]) : -1, B = compare ? idx(opt.compare[1]) : -1;
    const int hero = opt.hero.empty() ? -1 : idx(opt.hero);
    std::vector<int> field;  // opponents for hero / compare modes
    for (int i = 0; i < nb; ++i) if (i != hero && i != A && i != B) field.push_back(i);
    if ((hero >= 0 || compare) && field.empty()) { std::fprintf(stderr, "no field bots\n"); return 1; }

    // A job = one batch: hu -> one pairing x `deals`; sng -> one table seed x `rotations`.
    std::vector<std::pair<int, int>> pairs;
    if (!sng) {
        std::vector<std::pair<int, int>> all;
        if (compare || hero >= 0) for (int f : field) all.push_back({compare ? A : hero, f});
        else for (int i = 0; i < nb; ++i) for (int j = i + 1; j < nb; ++j) all.push_back({i, j});
        for (size_t k = 0; k < all.size(); ++k)
            if (int(k % size_t(opt.shards)) == opt.shard) pairs.push_back(all[k]);  // --shard: this machine's share
        if (pairs.empty()) { std::fprintf(stderr, "shard %d/%d has no pairings\n", opt.shard, opt.shards); return 1; }
    }
    if (opt.shards > 1) opt.seed = mix_seed(opt.seed, 0x5AA9D00ull + uint64_t(opt.shard));  // shards: other deals
    const int64_t pass = sng ? opt.tables : int64_t(pairs.size());
    const GameFactory make_hu = [&] { return std::make_unique<Holdem>(base); };
    const int bb = base.big_blind;

    std::vector<Totals> tot(nb);
    Acc diff;  // compare mode: A minus B
    std::vector<std::vector<Acc>> matrix(nb, std::vector<Acc>(nb));
    std::mutex mu;
    std::atomic<int64_t> next{0};
    const auto t_start = std::chrono::steady_clock::now();
    auto time_left = [&] {
        if (opt.minutes <= 0) return true;
        return std::chrono::duration<double>(std::chrono::steady_clock::now() - t_start).count() < opt.minutes * 60;
    };
    auto worker = [&] {
        for (int64_t k; (k = next++) < pass || (opt.minutes > 0 && time_left());) {
            if (opt.minutes > 0 && k >= pass && !time_left()) break;  // always finish one full pass (every pair plays)
            const uint64_t seed = mix_seed(opt.seed, uint64_t(k));
            if (!sng) {
                auto [i, j] = pairs[size_t(k % int64_t(pairs.size()))];
                const double scale = 100.0 / 2 / bb;  // chips per deal (2 seatings) -> bb/100
                auto run = [&](int a, int b) {
                    return play_match(make_hu, {bot_registry()[opt.bots[a]], bot_registry()[opt.bots[b]]}, opt.deals, seed, opt.memory);
                };
                auto st = run(i, j);
                std::vector<BotStats> st2;
                if (compare) st2 = run(B, j);
                std::lock_guard<std::mutex> lock(mu);
                tot[i].merge(st[0], j, scale);
                tot[j].merge(st[1], i, scale);
                for (double r : st[0].results) matrix[i][j].add(0, r * scale);
                for (double r : st[1].results) matrix[j][i].add(0, r * scale);
                if (compare) {
                    tot[B].merge(st2[0], j, scale);
                    for (double r : st2[0].results) matrix[B][j].add(0, r * scale);
                    for (int d = 0; d < opt.deals; ++d) diff.add(j, (st[0].results[d] - st2[0].results[d]) * scale);
                }
            } else {
                const int P = opt.sng.players;
                std::mt19937_64 rng(seed);
                std::vector<int> table;
                if (hero >= 0 || compare) {
                    table.push_back(compare ? A : hero);
                    while (int(table.size()) < P) table.push_back(field[rng() % field.size()]);
                } else {
                    std::vector<int> pool(nb);
                    for (int i = 0; i < nb; ++i) pool[i] = i;
                    std::shuffle(pool.begin(), pool.end(), rng);
                    for (int i = 0; int(table.size()) < P; ++i) table.push_back(pool[size_t(i) % pool.size()]);
                }
                auto run = [&](const std::vector<int>& t) {
                    std::vector<BotFactory> f;
                    for (int b : t) f.push_back(bot_registry()[opt.bots[b]]);
                    return play_sng(opt.sng, f, seed, opt.rotations, opt.memory);
                };
                auto st = run(table);
                std::vector<BotStats> st2;
                if (compare) { auto t2 = table; t2[0] = B; st2 = run(t2); }
                const double scale = 1.0 / opt.rotations;  // points per tournament
                std::lock_guard<std::mutex> lock(mu);
                for (int s = 0; s < P; ++s) tot[table[s]].merge(st[s], -1, scale);
                if (compare) {
                    tot[B].merge(st2[0], -1, scale);
                    diff.add(-1, (st[0].results[0] - st2[0].results[0]) * scale);
                }
            }
        }
    };
    std::vector<std::thread> pool;
    for (int t = 0; t < opt.threads; ++t) pool.emplace_back(worker);
    for (auto& t : pool) t.join();
    const double wall = std::chrono::duration<double>(std::chrono::steady_clock::now() - t_start).count();

    // Budget per bot: hu from the round-robin assumptions; sng from --decision-ms.
    const double pairs_c = opt.teams * (opt.teams - 1) / 2.0;
    const double cluster_hand_ms = 1000.0 * opt.cores * opt.hours * 3600 * opt.efficiency / (pairs_c * opt.contest_hands);
    const double local_bot_hand_ms = cluster_hand_ms / 2 / opt.slowdown;

    struct Row { int i; double mean, ci; };
    std::vector<Row> rows;
    for (int i = 0; i < nb; ++i) {
        if (tot[i].hands == 0) continue;
        auto [m, se] = tot[i].acc.mean_se();
        rows.push_back({i, m, 1.96 * se});
    }
    std::sort(rows.begin(), rows.end(), [](const Row& a, const Row& b) { return a.mean > b.mean; });

    const char* unit = sng ? "pts/table" : "bb/100";
    std::printf("variant=%s format=%s memory=%s  %.1f s wall, %d threads\n\n", opt.variant.c_str(), opt.format.c_str(),
                opt.memory == Memory::Hand ? "hand" : "match", wall, opt.threads);
    std::printf("%-16s %10s %9s %10s %8s %8s %8s %9s %7s %6s  %s\n", "bot", unit, "+-95%", "hands", "dec/hand",
                "med_ms", "p99_ms", "ms/hand", "illegal", "errors", "speed");
    FILE* csv = opt.csv.empty() ? nullptr : std::fopen((opt.csv + "_summary.csv").c_str(), "w");
    if (csv) std::fprintf(csv, "variant,format,bot,%s,ci95,hands,dec_per_hand,med_ms,p99_ms,ms_per_hand,illegal,errors,speed\n", unit);
    for (auto& r : rows) {
        auto& t = tot[r.i];
        double dph = double(t.decisions) / double(t.hands);
        double mean_ms = t.hist.n ? t.hist.sum / double(t.hist.n) / 1000 : 0;
        double ms_hand = mean_ms * dph, p99 = t.hist.pct(0.99) / 1000;
        bool ok = sng ? p99 <= opt.decision_ms : ms_hand <= local_bot_hand_ms;
        std::printf("%-16s %10.2f %9.2f %10" PRId64 " %8.2f %8.4f %8.4f %9.4f %7" PRId64 " %6" PRId64 "  %s\n",
                    opt.bots[r.i].c_str(), r.mean, r.ci, t.hands, dph, t.hist.pct(0.5) / 1000, p99, ms_hand, t.illegal,
                    t.errors, ok ? "ok" : "TOO SLOW");
        if (csv)
            std::fprintf(csv, "%s,%s,%s,%.4f,%.4f,%" PRId64 ",%.3f,%.5f,%.5f,%.5f,%" PRId64 ",%" PRId64 ",%s\n",
                         opt.variant.c_str(), opt.format.c_str(), opt.bots[r.i].c_str(), r.mean, r.ci, t.hands, dph,
                         t.hist.pct(0.5) / 1000, p99, ms_hand, t.illegal, t.errors, ok ? "ok" : "too_slow");
    }
    if (csv) std::fclose(csv);
    if (compare) {
        auto [m, se] = diff.mean_se();
        std::printf("\n%s minus %s: %+.2f %s  (95%% CI %+.2f .. %+.2f)%s\n", opt.compare[0].c_str(), opt.compare[1].c_str(),
                    m, unit, m - 1.96 * se, m + 1.96 * se, std::fabs(m) > 1.96 * se ? "" : "  not significant");
        if (!opt.csv.empty()) {
            FILE* f = std::fopen((opt.csv + "_compare.csv").c_str(), "w");
            if (f) {
                std::fprintf(f, "variant,format,a,b,diff,ci95\n%s,%s,%s,%s,%.4f,%.4f\n", opt.variant.c_str(), opt.format.c_str(),
                             opt.compare[0].c_str(), opt.compare[1].c_str(), m, 1.96 * se);
                std::fclose(f);
            }
            // Paired difference per opponent (heads-up), for scoring rules that weigh opponents differently.
            FILE* g = std::fopen((opt.csv + "_compare_by_opp.csv").c_str(), "w");
            if (g) {
                std::fprintf(g, "opponent,a_bb100,b_bb100,diff,ci95,n\n");
                for (auto& [j, st] : diff.strata) {
                    double n = st[0], mean = st[1] / n;
                    double var = n > 1 ? std::max(0.0, (st[2] - n * mean * mean) / (n - 1)) : 0;
                    std::string opp = j >= 0 ? opt.bots[size_t(j)] : "tables";
                    double am = j >= 0 && !matrix[A][j].strata.empty() ? matrix[A][j].mean_se().first : NAN;
                    double bm = j >= 0 && !matrix[B][j].strata.empty() ? matrix[B][j].mean_se().first : NAN;
                    std::fprintf(g, "%s,%.4f,%.4f,%.4f,%.4f,%.0f\n", opp.c_str(), am, bm, mean, 1.96 * std::sqrt(var / n), n);
                }
                std::fclose(g);
            }
        }
    }
    if (sng)
        std::printf("\nSpeed check: 99th-percentile decision time must stay under %.2f ms (--decision-ms).\n", opt.decision_ms);
    else
        std::printf("\nBudget: %d teams round robin, %d hands/pair, %.0f cores x %.1f h at %.0f%% efficiency\n"
                    "  -> %.2f ms per hand for both bots on the cluster; per bot on this machine (slowdown %.1fx): %.2f ms/hand\n",
                    opt.teams, opt.contest_hands, opt.cores, opt.hours, 100 * opt.efficiency, cluster_hand_ms, opt.slowdown,
                    local_bot_hand_ms);
    if (!sng && !opt.csv.empty()) {
        FILE* f = std::fopen((opt.csv + "_pairs.csv").c_str(), "w");
        if (f) {
            std::fprintf(f, "bb/100 row vs col");
            for (auto& b : opt.bots) std::fprintf(f, ",%s", b.c_str());
            std::fprintf(f, "\n");
            for (int i = 0; i < nb; ++i) {
                std::fprintf(f, "%s", opt.bots[i].c_str());
                for (int j = 0; j < nb; ++j) {
                    if (matrix[i][j].strata.empty()) std::fprintf(f, ",");
                    else std::fprintf(f, ",%.2f", matrix[i][j].mean_se().first);
                }
                std::fprintf(f, "\n");
            }
            std::fclose(f);
        }
        // Long form with raw sums per ordered pairing, so shards from several machines can be merged exactly
        // (tools/merge_shards.py): n = deals, sum and sumsq of bb/100 per deal (both seatings).
        FILE* g = std::fopen((opt.csv + "_pairs_long.csv").c_str(), "w");
        if (g) {
            std::fprintf(g, "variant,row,col,n,sum,sumsq\n");
            for (int i = 0; i < nb; ++i)
                for (int j = 0; j < nb; ++j)
                    for (auto& [id, s] : matrix[i][j].strata)
                        std::fprintf(g, "%s,%s,%s,%.0f,%.6f,%.6f\n", opt.variant.c_str(), opt.bots[i].c_str(),
                                     opt.bots[j].c_str(), s[0], s[1], s[2]);
            std::fclose(g);
        }
    }
}
