#pragma once
#include "world.hpp"
#include <bitset>

namespace lab {
// Independent research rules. Names describe functional proxies, not game data.
enum Order { Unaffiliated, Trade, Inquiry, Ritual, Vanguard };
enum class Policy { Adaptive, Expansion, Watch };
enum class Intervention { Route, Scout, Settle, Guard, Army, None };
struct Expedition {
    int pos=-1, wait=0;
    std::vector<int> route; // Destination first, next step last.
    bool operator==(const Expedition&) const = default;
};
constexpr int max_squads=3;
enum class Unit { Infantry, Shield, Siege };
struct Squad {
    int pos=-1, hp=0, wait=0;
    Unit kind=Unit::Infantry;
    bool operator==(const Squad&) const = default;
};
struct Contact {
    int pos, owner, hp;
    bool operator==(const Contact&) const = default;
};
struct Player {
    std::array<Squad,max_squads> troops{};
    std::vector<Contact> rivals;
    std::bitset<majors> wars;
    std::array<int,majors> war_start{}, truce_until{};
    std::bitset<majors> seen_final_project;
    bool respond=true;
    bool alerted(int owner) const { return respond && seen_final_project[owner]; }
    int era=0, gold=0, culture=0, treaties=0, launches=0, festivals=0;
    int first_war=0, battles=0, fallen=0, taken=0, ceded=0, eliminated=0;
    int home=-1;

    Expedition settler;
    int scout_wait=0, builder=-1, work_left=0, improvements=0;
    int interceptions=0, failed_sites=0, first_warning=0, first_raid=0, joined_turn=0;
    int bonus_credit=0;
    std::vector<int> threats;
    std::bitset<cells> improved, resorts;
    bool building_resort=false;
    int resort_starts=0, resort_completions=0;
    int id=0, scout=0, heading=0, round=0;
    int population=1, food=0, supply=0, guards=1, knowledge=0;
    int contacts=0, invitations=0, warnings=0;
    int raids=0, losses=0, breaches=0, cleared=0, second_city=0;
    Order order=Unaffiliated;
    std::vector<int> cities;
    // Foreign ownership is last seen. Only our own holdings have a distance.
    struct Border {
        int8_t owner=-1, ring=-1;
        bool operator==(const Border&) const = default;
    };
    std::vector<Border> borders;
    std::vector<int> owned;
    int resort_radius=1;
    bool unclaimed(int p) const { return borders.empty() || borders[p].owner<0; }
    bool local(int p) const { return borders.empty() || borders[p].ring==1; }
    void lose_plot(int p) {
        resorts.reset(p);
        if(improved[p]) { improved.reset(p); --improvements; }
        if(builder==p) { builder=-1; work_left=0; building_resort=false; }
    }
    // Own recent conquests only. Empty when the garrison policy is disabled.
    std::vector<int> occupied_until;
    std::bitset<cells> known, visible, blocked;
    std::array<Tile,cells> memory{};
    std::vector<int> discovered;
    bool operator==(const Player&) const = default;
};

struct Action {
    int heading=-1, site=-1;
    bool recruit=false;
    int work=-1;
    Order join=Unaffiliated;
    bool operator==(const Action&) const = default;
};

constexpr int settlement_cost=38, builder_cost=10, guard_cost=13, max_cities=6;
inline int nearest(const std::vector<int>& towns,int p) {
    int best=width+height;
    for(int t:towns) best=std::min(best,distance(t,p));
    return best;
}

inline int site_score(const Player& v,int p) {
    const auto& t=v.memory[p];
    if(!v.known[p] || t.land==Sea || t.feature!=Empty || v.blocked[p] || !v.unclaimed(p)) return -1;
    int d=nearest(v.cities,p);
    if(d<4 || d>7) return -1;
    int value=10-d+(t.land==Grove?3:t.land==Plain?2:1);
    for(int q:geometry.adjacent[p])
        if(q>=0 && v.known[q] && v.memory[q].land!=Sea) value++;
    return value;
}

// Only the player's observations and remembered tiles cross this boundary.
// Checking an unseen settlement conflict belongs to the engine after submission.
inline Action decide(const Player& v, Policy style, Intervention change=Intervention::None) {
    Action a;
    bool threatened=v.warnings>0;
    auto choose=[&](Order o){
        if(a.join==Unaffiliated && (v.invitations & (1<<o))) a.join=o;
    };
    if(v.order==Unaffiliated) {
        if(threatened || style==Policy::Watch) choose(Vanguard);
        if(style==Policy::Expansion) choose(Trade);
        choose(Inquiry); choose(Ritual); choose(Trade); choose(Vanguard);
    }

    int best=-10000;
    for(int d=0;!v.scout_wait && d<6;d++) {
        int q=geometry.adjacent[v.scout][d];
        if(q<0 || !v.known[q] || v.memory[q].land==Sea) continue;
        int value=(d==v.heading?3:0)-(v.memory[q].land==Plain?0:2);
        if(style!=Policy::Expansion && v.guards>0)
            for(int threat:v.threats)
                if(q==threat) value+=60;
        // Explore the frontier, then seek known points of interest.
        for(int p:geometry.sight[q]) {
            if(!v.known[p]) { value+=3; continue; }
            int dist=distance(p,q);
            Feature f=v.memory[p].feature;
            if(f==Camp && v.guards>0) value+=(3-dist)*(threatened?18:9);
            if(f==Shrine) value+=(3-dist)*8;
        }
        if(value>best) { best=value; a.heading=d; }
    }
    int reserve=style==Policy::Watch ? 3 : style==Policy::Expansion ? 0 : 1;
    if(threatened && style!=Policy::Expansion) reserve+=v.warnings;
    if(change==Intervention::Guard && threatened) reserve=std::max(reserve,1+v.warnings);
    // Defer new improvements only while saving for a settler. Ongoing work continues.
    bool saving=change==Intervention::Settle && v.settler.pos<0 && v.cities.size()<max_cities;
    if(v.guards<reserve && v.supply>=guard_cost) {
        a.recruit=true;
    } else if(!saving && v.builder<0 && v.improvements<int(v.cities.size()) &&
              v.supply>=builder_cost && (v.cities.size()>1 || style!=Policy::Expansion)) {
        for(int c:v.cities) {
            for(int q:geometry.adjacent[c]) {
                if(q>=0 && v.local(q) && v.known[q] && v.memory[q].land!=Sea &&
                   v.memory[q].feature==Empty && !v.improved[q] && !v.resorts[q]) {
                    a.work=q;
                    return a;
                }
            }
        }
    }
    if(a.recruit) return a;
    if(v.settler.pos<0 && v.supply>=settlement_cost && v.cities.size()<max_cities) {
        best=-1;
        for(int p:v.discovered) {
            int value=site_score(v,p);
            if(value>best) { best=value; a.site=p; }
        }
        if(a.site<0 && v.guards<2) a.recruit=true;
    } else if(v.cities.size()>=max_cities && v.guards<4 && v.supply>=guard_cost) {
        a.recruit=true;
    }
    return a;
}
} // namespace lab
