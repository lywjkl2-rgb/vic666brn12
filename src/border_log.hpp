#pragma once
#include "resort_clock.hpp"

namespace lab {
// Evaluate alternative radii on the SAME pre-action state. These measurements
// are not available to the policy and never submit a construction order.
struct BorderLog {
    std::array<std::array<int,3>,majors> ready{};
    void before(const Game& g) {
        for(const auto& v:g.players) {
            auto& first=ready[v.id];
            if(v.eliminated || first[0] || v.knowledge<resort_science) continue;
            resort_sites(v,3,[&](int p) {
                int d=v.borders[p].ring;
                if(!first[d-1] && !v.improved[p] && !v.resorts[p] && beach(v,p).eligible())
                    for(int i=d-1;i<3;++i) if(!first[i]) first[i]=g.round+1;
                return first[0]!=0;
            });
        }
    }

    static void header(std::ostream& out) {
        out<<",disputes,foreign_disputes,captures,transferred,gain1,gain2,gain3,gain4,gain5";
        for(int i=0;i<majors;++i)
            for(auto name:{"owned","within1_","within2_","within3_","ring1_","ring2_","ring3_"})
                out<<','<<name<<i;
    }
    void write(std::ostream& out,const Game& g) const {
        const auto& t=g.conflict.territory;
        out<<','<<t.disputes<<','<<t.foreign_disputes<<','<<t.captures<<','<<t.transferred;
        for(int i=1;i<=5;++i) out<<','<<t.gains[i];
        std::bitset<cells> seen;
        for(const auto& v:g.players) {
            out<<','<<v.owned.size();
            for(int turn:ready[v.id]) out<<','<<turn;
            for(int count:t.completed[v.id]) out<<','<<count;
            for(int p:v.owned) {
                if(seen[p] || t.owner(g.world,p)!=v.id || v.borders[p].owner!=v.id ||
                   v.borders[p].ring!=distance(t.parent[p],p) || !v.visible[p])
                    throw std::logic_error("inconsistent territory");
                seen.set(p);
            }
        }
        for(const auto& city:t.cities) for(int p:city.plots)
            if(!seen[p] || t.parent[p]!=city.center) throw std::logic_error("missing plot");
    }

    // The replay frame deliberately has no World or Territory argument.
    static void frame(std::ostream& out,const Player& v) {
        out<<"{\"turn\":"<<v.round<<",\"home\":"<<v.home<<",\"owned\":"<<v.owned.size()
           <<",\"cities\":"<<v.cities.size()<<",\"tiles\":[";
        bool comma=false;
        for(int p:v.discovered) {
            if(distance(v.home,p)>5) continue;
            if(comma) out<<',';
            comma=true;
            out<<'['<<p<<','<<v.memory[p].land<<','<<v.memory[p].feature<<','<<v.visible[p]
               <<','<<int(v.borders[p].owner)<<','<<int(v.borders[p].ring)
               <<','<<v.improved[p]<<','<<v.resorts[p]<<']';
        }
        out<<"]}";
    }
};
}
