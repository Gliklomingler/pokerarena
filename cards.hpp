#pragma once
// Cards and a hand evaluator for any number of cards (best 5-card hand), standard or short deck.
#include <algorithm>
#include <cstdint>
#include <string>

using Card = uint8_t;  // 0..51: rank = c / 4 (0 = deuce .. 12 = ace), suit = c % 4

inline int rank_of(Card c) { return c >> 2; }
inline int suit_of(Card c) { return c & 3; }
inline Card make_card(int rank, int suit) { return Card(rank * 4 + suit); }

inline std::string card_str(Card c) {
    static const char* R = "23456789TJQKA";
    static const char* S = "cdhs";
    return {R[rank_of(c)], S[suit_of(c)]};
}

// Hand value: category in bits 20+, then up to five 4-bit ranks. Higher is better; equal = tie.
// In short-deck mode the category codes of FLUSH and FULL_HOUSE are swapped (a flush beats a full house there).
enum HandCat : uint32_t { HIGH_CARD, PAIR, TWO_PAIR, TRIPS, STRAIGHT, FLUSH, FULL_HOUSE, QUADS, STRAIGHT_FLUSH };
inline int hand_category(uint32_t v) { return int(v >> 20); }

namespace detail {
inline int popcount(uint32_t x) {  // portable (MSVC has no __builtin_popcount)
    int n = 0;
    for (; x; x &= x - 1) ++n;
    return n;
}
// Top rank of the highest straight in a rank mask, or -1.
// Standard deck: A-2-3-4-5 is the lowest straight (top rank 3). Short deck: A-6-7-8-9 (top rank 7).
inline int straight_top(uint32_t m, bool short_deck) {
    const int low = short_deck ? 4 : 0;           // lowest rank in the deck
    uint32_t w = ((m >> low) << 1) | ((m >> 12) & 1);  // bit 0 = ace played low
    for (int top = 13 - low; top >= 4; --top)
        if (((w >> (top - 4)) & 0x1F) == 0x1F) return top - 1 + low;
    return -1;
}
// The k highest ranks in m as 4-bit fields, the first at bit `shift`, then shift-4, ...
inline uint32_t kickers(uint32_t m, int k, int shift) {
    uint32_t v = 0;
    for (int r = 12; r >= 0 && k > 0; --r)
        if ((m >> r) & 1) { v |= uint32_t(r) << shift; shift -= 4; --k; }
    return v;
}
inline uint32_t cat(uint32_t c, bool short_deck) {
    if (short_deck && c == FLUSH) return uint32_t(FULL_HOUSE) << 20;
    if (short_deck && c == FULL_HOUSE) return uint32_t(FLUSH) << 20;
    return c << 20;
}
}  // namespace detail

// Value of the best 5-card hand among n cards (n >= 5).
inline uint32_t evaluate(const Card* cs, int n, bool short_deck = false) {
    using detail::cat;
    uint32_t suit_mask[4] = {0, 0, 0, 0}, ranks = 0;
    int count[13] = {0};
    for (int i = 0; i < n; ++i) {
        int r = rank_of(cs[i]);
        suit_mask[suit_of(cs[i])] |= 1u << r;
        ranks |= 1u << r;
        ++count[r];
    }
    uint32_t best = 0;
    for (int s = 0; s < 4; ++s) {
        if (detail::popcount(suit_mask[s]) < 5) continue;
        int sf = detail::straight_top(suit_mask[s], short_deck);
        uint32_t v = sf >= 0 ? cat(STRAIGHT_FLUSH, short_deck) | (uint32_t(sf) << 16)
                             : cat(FLUSH, short_deck) | detail::kickers(suit_mask[s], 5, 16);
        best = std::max(best, v);
    }
    if (hand_category(best) == STRAIGHT_FLUSH) return best;

    int quad = -1, t[13], p[13], nt = 0, np = 0;
    for (int r = 12; r >= 0; --r) {
        if (count[r] >= 4 && quad < 0) quad = r;
        else if (count[r] >= 3) t[nt++] = r;
        else if (count[r] == 2) p[np++] = r;
    }
    uint32_t v;
    int st;
    if (quad >= 0)
        v = cat(QUADS, short_deck) | (uint32_t(quad) << 16) | detail::kickers(ranks & ~(1u << quad), 1, 12);
    else if (nt >= 1 && (nt >= 2 || np >= 1))
        v = cat(FULL_HOUSE, short_deck) | (uint32_t(t[0]) << 16) |
            (uint32_t(std::max(nt >= 2 ? t[1] : -1, np >= 1 ? p[0] : -1)) << 12);
    else if ((st = detail::straight_top(ranks, short_deck)) >= 0)
        v = cat(STRAIGHT, short_deck) | (uint32_t(st) << 16);
    else if (nt == 1)
        v = cat(TRIPS, short_deck) | (uint32_t(t[0]) << 16) | detail::kickers(ranks & ~(1u << t[0]), 2, 12);
    else if (np >= 2)
        v = cat(TWO_PAIR, short_deck) | (uint32_t(p[0]) << 16) | (uint32_t(p[1]) << 12) |
            detail::kickers(ranks & ~(1u << p[0]) & ~(1u << p[1]), 1, 8);
    else if (np == 1)
        v = cat(PAIR, short_deck) | (uint32_t(p[0]) << 16) | detail::kickers(ranks & ~(1u << p[0]), 3, 12);
    else
        v = cat(HIGH_CARD, short_deck) | detail::kickers(ranks, 5, 16);
    return std::max(v, best);
}

// The deck and hand ranking of the game being played. Bots get a pointer to it in every Observation.
struct HandRules {
    bool short_deck = false;  // 36 cards (6..A); flush beats full house; A-6-7-8-9 is the lowest straight
    int min_rank() const { return short_deck ? 4 : 0; }
    bool in_deck(Card c) const { return rank_of(c) >= min_rank(); }
    uint32_t eval(const Card* cs, int n) const { return evaluate(cs, n, short_deck); }
};
