#pragma once
#include "choice.hpp"

namespace lab {
enum class ExpansionMode { Original, Fixed, Conditional, Learned };
struct Window {
    int start=1, end=30;
    ExpansionMode mode=ExpansionMode::Original;
    int early() const { return std::max(start,end-10); }
};

constexpr const char* expansion_names[]={
    "cities","population","supply","facilities","settler","builder","guards",
    "barbarians","wars","enemies","raids","sites","quality","plains","hills","explored"
};
using ExpansionView=std::array<int,std::size(expansion_names)>;

// One flood fill from all our cities over remembered land. The score and
// distance filters are shared with the settler. Hidden occupancy is unknown.
inline ExpansionView expansion_view(const Player& v) {
    std::bitset<cells> seen;
    std::array<int,cells> queue;
    int count=0,sites=0,quality=0,plains=0,hills=0,enemies=0;
    for(int c:v.cities) {
        seen.set(c);
        queue[count++]=c;
    }
    for(int i=0;i<count;++i) {
        int p=queue[i];
        for(int q:geometry.adjacent[p]) {
            if(q<0 || seen[q] || !v.known[q] || v.memory[q].land==Sea) continue;
            seen.set(q);
            queue[count++]=q;
        }
        int score=site_score(v,p);
        if(score<0) continue;
        ++sites;
        quality=std::max(quality,score);
        plains+=v.memory[p].land==Plain;
        hills+=v.memory[p].land==Ridge;
    }
    for(const auto& u:v.rivals) enemies+=v.wars[u.owner];
    return {int(v.cities.size()),v.population,v.supply,v.improvements,v.settler.pos>=0,
            v.builder>=0,v.guards,v.warnings,int(v.wars.count()),enemies,v.raids,sites,
            quality,plains,hills,int(v.discovered.size())};
}

inline bool prioritize_settler(const ExpansionView& x) {
    const auto& [towns,pop,supply,facilities,settler,builder,guards,barbarians,wars,
                 enemies,raids,sites,quality,plains,hills,explored]=x;
    return towns<max_cities && !settler && sites>0 && !barbarians && !enemies &&
           supply<settlement_cost+builder_cost;
}

struct ExpansionRun {
    std::array<ExpansionView,2> states{};
    std::array<int,2> actions{-1,-1};
    std::array<int,4> losses{};
    int until=0;

    // Called before the next round. An action of one keeps priority until
    // the next checkpoint. Zero returns to ordinary construction permanently.
    void before(Game& game,Window w,const std::array<ChoicePolicy,2>& rules) {
        const auto& v=game.players[0];
        int t=game.round;
        if(w.mode==ExpansionMode::Original || t<w.start-1 || v.eliminated) return;
        if(w.mode==ExpansionMode::Conditional) {
            if(t<w.end && v.settler.pos<0 && v.cities.size()<max_cities &&
               prioritize_settler(expansion_view(v))) until=t+1;
        } else if(w.mode==ExpansionMode::Fixed) {
            until=w.end;
        } else {
            if(t==w.start-1) until=w.early();
            if(t==until && (t==w.early() || t==w.end)) {
                int stage=t==w.end;
                states[stage]=expansion_view(v);
                actions[stage]=rules[stage].alternate(states[stage]);
                if(actions[stage]) until=stage?w.end+10:w.end;
            }
        }
        game.change=Intervention::Settle;
        game.change_until=until;
    }
};
} // namespace lab
