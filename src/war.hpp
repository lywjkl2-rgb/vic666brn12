#pragma once
#include "field_log.hpp"

namespace lab {
constexpr int muster_cost=32;
struct Move {
    int destination=-1;
    int attack_owner=-1;
    bool operator==(const Move&) const = default;
};
struct Orders {
    int objective=-1, danger=-1;
    bool grouping=false, retreating=false, holding=false, reserving=false;
    int declare_on=-1, muster_at=-1;
    std::array<Move,max_squads> moves{};
    bool operator==(const Orders&) const = default;
};

// Only player memory is available to strategy. In particular a remembered city
// can still draw a march even if a third party captured it under fog.
inline Orders plan_war(const Player& v,Policy style,bool capitals=false,
                       bool allow_declaration=true,int defense_range=width+height) {
    Orders orders;
    int objective=-1, best=width+height, priority=best;
    bool marching=false;
    for(int p:v.discovered) {
        auto t=v.memory[p];
        if(t.owner<0 || t.owner==v.id) continue;
        int d=nearest(v.cities,p);
        if(v.round+1<=v.truce_until[t.owner]) continue;
        bool capital=capitals && t.feature==Capital;
        int score=d-(v.alerted(t.owner)?6:0)-(capital?width+height:0);
        if(score<priority) { priority=score; best=d; objective=p; marching=capital; }
    }
    orders.objective=objective;
    int army=0;
    for(auto& unit:v.troops) army+=unit.hp>0;
    if(allow_declaration && objective>=0 && !v.wars[v.memory[objective].owner] &&
       army>=(style==Policy::Watch?3:1) && (marching || best<=(style==Policy::Watch?7:18)))
        orders.declare_on=v.memory[objective].owner;

    int danger=-1;
    int closest=width+height+1;
    for(auto r:v.rivals) {
        if(!v.wars[r.owner]) continue;
        int d=nearest(v.cities,r.pos);
        if(d<=defense_range && (!marching || d<=2) && d<closest) {
            danger=r.pos;
            closest=d;
        }
    }
    orders.danger=danger;
    if(army<max_squads && (objective>=0 || v.wars.any()) &&
       v.supply>=muster_cost+(style==Policy::Expansion && !v.wars.any()?settlement_cost:0)) {
        int target=danger>=0?danger:objective;
        orders.muster_at=v.cities.front();
        for(int c:v.cities)
            if(target>=0 && distance(c,target)<distance(orders.muster_at,target))
                orders.muster_at=c;
    }
    for(int i=0;i<max_squads;i++) {
        auto& u=v.troops[i];
        if(u.pos<0 || u.wait) continue;
        auto& move=orders.moves[i];
        int target=danger>=0?danger:objective;
        // Prefer nearby exposed enemies over the strategic objective.
        for(auto r:v.rivals) {
            if(!v.wars[r.owner] && orders.declare_on!=r.owner) continue;
            if(distance(u.pos,r.pos)==1) {
                move={r.pos,r.owner};
                break;
            }
        }
        if(move.destination>=0 || target<0 || target==u.pos) continue;
        auto trip=dispatch(v,target,u.pos);
        if(trip.route.empty()) continue;
        int q=trip.route.back(), owner=v.memory[q].owner;
        if(owner>=0 && owner!=v.id) {
            if(v.visible[q] && (v.wars[owner] || orders.declare_on==owner))
                move={q,owner};
        } else move.destination=q;
    }
    return orders;
}

// Engine-only adjudication. All orders are frozen before any player acts.
enum class Project { Idle, Lab, Theatre, Market, Launch, Festival, Museum };
struct City {
    Project project=Project::Idle;
    int work=0;
    bool lab=false, theatre=false, market=false, museum=false;
    int writing_age=0, dig_age=0, books=0;
    bool operator==(const City&) const = default;
};

struct Conflict {
    std::vector<City> industry; // Allocated only for long campaigns.
    std::array<int,cells> damage{};
    std::array<int,cells> last_hit{};

    static void declare(Player& a,Player& b,int turn) {
        if(a.id==b.id || a.eliminated || b.eliminated) return;
        if(a.wars[b.id] || turn<=a.truce_until[b.id] || turn<=b.truce_until[a.id]) return;
        a.war_start[b.id]=b.war_start[a.id]=turn;
        a.wars.set(b.id);
        b.wars.set(a.id);
        if(!a.first_war) a.first_war=turn;
        if(!b.first_war) b.first_war=turn;
    }

    static void muster(Player& v,int p) {
        if(p<0 || v.supply<muster_cost ||
           std::find(v.cities.begin(),v.cities.end(),p)==v.cities.end()) return;
        for(auto& u:v.troops) if(!u.hp) {
            v.supply-=muster_cost;
            if(v.era>=2) u={p,6,0,Unit::Siege};
            else if(v.era==1) u={p,7,0,Unit::Shield};
            else u={p,5,0};
            return;
        }
    }

    static void hit(Player& v,Squad& u,int amount) {
        u.hp-=amount;
        if(u.hp<=0) { u={}; v.fallen++; }
    }

    void transfer(World& w,int p,Player& from,Player& to,int turn,FieldLog* log=nullptr) {
        if(log) log->transfer(p,from.id,to.id,turn);
        if(!to.occupied_until.empty()) to.occupied_until[p]=turn+5;
        if(!from.occupied_until.empty()) from.occupied_until[p]=0;
        const int share=from.population/int(from.cities.size());
        from.population-=share;
        to.population+=share;
        std::erase(from.cities,p);
        to.cities.push_back(p);
        if(to.cities.size()==2 && !to.second_city) to.second_city=turn;
        from.ceded++;
        to.taken++;
        if(!industry.empty()) {
            industry[p].work=0;
            industry[p].project=Project::Idle;
        }
        damage[p]=0;
        w.tiles[p].owner=to.id;
        // A transfer is public to both participants even if the defender
        // loses its only source of vision there.
        from.memory[p]=to.memory[p]=w.tiles[p];
        for(int q:geometry.adjacent[p]) {
            if(q<0) continue;
            from.resorts.reset(q);
            if(from.improved[q]) {
                from.improved.reset(q);
                from.improvements--;
            }
            if(from.builder==q) { from.builder=-1; from.work_left=0; from.building_resort=false; }
        }
        if(from.cities.empty()) {
            from.eliminated=turn;
            from.scout=-1;
            from.settler={};
            from.troops={};
            from.guards=from.food=from.supply=from.improvements=0;
            from.improved.reset();
            from.resorts.reset();
            from.building_resort=false;
            from.builder=-1;
            from.work_left=0;
            from.visible.reset();
            from.rivals.clear();
            from.threats.clear();
            from.warnings=0;
        }
    }

    void resolve(World& w,std::array<Player,majors>& seats,Player& a,
                 Squad& u,Move order,int turn,FieldLog* log=nullptr) {
        if(!u.hp) return;
        if(u.wait) { u.wait--; return; }
        int p=order.destination;
        if(p<0 || p>=cells || distance(u.pos,p)!=1 || w.tiles[p].land==Sea) return;
        int owner=w.tiles[p].owner;
        if(order.attack_owner<0) {
            if(owner>=0 && owner!=a.id) return;
            for(auto& b:seats) if(a.id!=b.id)
                for(auto& other:b.troops) if(other.pos==p) return;
            u.pos=p;
            u.wait=travel_time(w.tiles[p].land)-1;
            return;
        }
        int id=order.attack_owner;
        if(id>=majors || !a.wars[id] || !a.visible[p]) return;
        Player& b=seats[id];
        const bool ridge=w.tiles[p].land==Ridge;
        for(auto& defender:b.troops) if(defender.pos==p) {
            a.battles++; b.battles++;
            hit(b,defender,ridge?2:3);
            hit(a,u,u.kind==Unit::Shield?1:2);
            return;
        }
        if(owner!=id) return;
        if(log && a.id==0) log->assault(p,turn);
        a.battles++; b.battles++;
        if(turn-last_hit[p]>3) damage[p]=0;
        last_hit[p]=turn;
        const int resistance=4+int(ridge)+int(w.tiles[p].feature==Capital);
        if(b.guards>0) { b.guards--; damage[p]++; }
        else damage[p]+=2;
        if(u.kind==Unit::Siege) damage[p]++;
        hit(a,u,1+int(b.order==Vanguard));
        if(damage[p]>=resistance && u.hp>0) {
            transfer(w,p,b,a,turn,log);
            u.pos=p;
        }
    }
};

inline int held_capitals(const Player& v) {
    // The fixed map has four founding capitals per land belt. Only count
    // owned, observed capitals, never inspect unexplored enemy starts.
    int held=0;
    for(int p:v.cities)
        if((p%width<width/2)==(v.home%width<width/2) && v.memory[p].feature==Capital)
            held++;
    return held;
}

inline bool controls_region(const Player& v) {
    return held_capitals(v)==majors/2;
}
} // namespace lab
