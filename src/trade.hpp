#pragma once
#include "simulation.hpp"
#include <ostream>

namespace lab {
enum class TradeMode { Off, Control, Plus };
constexpr int trade_range=15;

struct Connection {
    int origin=-1, destination=-1, partner=-1, length=0;
    bool operator==(const Connection&) const = default;
};

// Only public observations. A visible city establishes contact this turn.
// Multi-source BFS breaks ties in own-city order, then in compass order.
inline Connection choose_route(const Player& v) {
    if(v.eliminated || v.knowledge<coast_science) return {};
    auto candidate=[&](int p) {
        const auto& t=v.memory[p];
        return v.visible[p] && (t.feature==Capital || t.feature==Town)
            && t.owner>=0 && t.owner<majors && t.owner!=v.id && !v.wars[t.owner];
    };
    if(std::none_of(v.discovered.begin(),v.discovered.end(),candidate)) return {};
    struct Stop { int pos, start, steps; };
    std::array<Stop,cells> queue;
    std::bitset<cells> seen;
    int end=0;
    for(int c:v.cities) {
        queue[end++]={c,c,0};
        seen.set(c);
    }
    for(int i=0;i<end;++i) {
        auto [pos,start,steps]=queue[i];
        if(steps==trade_range) break;
        for(int p:geometry.adjacent[pos]) {
            if(p<0 || seen[p] || !v.known[p]) continue;
            seen.set(p);
            if(candidate(p)) return {start,p,v.memory[p].owner,steps+1};
            if(v.memory[p].land==Sea && v.knowledge<ocean_science && !known_coast(v,p)) continue;
            queue[end++]={p,start,steps+1};
        }
    }
    return {};
}

struct TradeRoute {
    Connection route;
    int first=0, starts=0, turns=0, first_length=0;
    std::array<int,majors> duration{}, base{}, extra{};

    // Engine settles a lost link. Reveal neither hidden owner nor terrain to the planner.
    void advance(const Game& g,TradeMode mode,int output,std::array<int,majors>& pressure,int seat=0) {
        const auto& v=g.players[seat];
        if(route.partner>=0 && (v.eliminated || v.wars[route.partner] ||
           g.world.tiles[route.origin].owner!=seat ||
           g.world.tiles[route.destination].owner!=route.partner)) route={};
        if(route.partner<0) {
            route=choose_route(v);
            if(route.partner<0) return;
            if(!starts) { first=g.round; first_length=route.length; }
            ++starts;
        }
        int j=route.partner;
        ++turns;
        ++duration[j];
        base[j]+=output;
        if(mode==TradeMode::Plus) {
            int due=base[j]/4;
            pressure[j]+=due-extra[j];
            extra[j]=due;
        }
    }

    static void header(std::ostream& out) {
        out<<",trade_first,trade_starts,trade_turns,trade_length";
        for(int j=1;j<majors;++j) for(auto k:{"duration","base","extra"}) out<<",trade_"<<k<<j;
    }
    void write(std::ostream& out) const {
        out<<','<<first<<','<<starts<<','<<turns<<','<<first_length;
        for(int j=1;j<majors;++j) out<<','<<duration[j]<<','<<base[j]<<','<<extra[j];
    }
};
} // namespace lab
