#pragma once
#include "policy.hpp"

namespace lab {
struct Patrol {
    int target=-1, due=0;
};

struct Game {
    World world;
    std::array<Player,majors> players{};
    std::array<Patrol,camps> patrols{};
    bool societies;
    int round=0;

    explicit Game(uint64_t seed,bool enabled=true):world(seed),societies(enabled) {
        for(int i=0;i<majors;i++) {
            auto& v=players[i];
            v.id=i;
            v.scout=world.starts[i];
            v.cities.push_back(v.scout);
            observe(v);
        }
    }

    void invite(Player& v, Order o) const {
        if(societies && v.order==Unaffiliated) v.invitations|=1<<o;
    }

    void observe(Player& v) const {
        v.visible.reset();
        auto reveal=[&](int center){
            for(int p:geometry.sight[center]) {
                v.visible.set(p);
                const Tile& tile=world.tiles[p];
                if(tile.feature!=v.memory[p].feature &&
                   (tile.feature==Town || tile.feature==Capital || tile.feature==League))
                    for(int q:geometry.sight[p]) v.blocked.set(q);
                v.memory[p]=tile;
                if(v.known[p]) continue;
                v.known.set(p);
                v.discovered.push_back(p);
                if(v.memory[p].feature==League) {
                    v.contacts++;
                    invite(v,Trade);
                }
                if(v.memory[p].feature==Spring) invite(v,Inquiry);
            }
        };
        reveal(v.scout);
        for(int c:v.cities) reveal(c);
    }

    void cancel(Patrol& r) {
        if(r.target>=0) players[r.target].warnings--;
        r.target=-1;
    }

    bool clear_site(int p) const {
        if(world.tiles[p].land==Sea || world.tiles[p].feature!=Empty) return false;
        for(int q:geometry.sight[p]) {
            Feature f=world.tiles[q].feature;
            if(f==Town || f==Capital || f==League) return false;
        }
        return true;
    }

    void execute(Player& v,const Action& a) {
        if(a.join!=Unaffiliated && v.order==Unaffiliated &&
           (v.invitations & (1<<a.join))) {
            v.order=a.join;
            v.invitations=0;
        }
        if(a.recruit && v.supply>=guard_cost) {
            v.supply-=guard_cost;
            v.guards++;
        } else if(a.site>=0 && a.site<cells && v.known[a.site] &&
                  v.supply>=settlement_cost && v.cities.size()<max_cities) {
            auto& t=world.tiles[a.site];
            int d=nearest(v.cities,a.site);
            if(d>=4 && d<=7 && clear_site(a.site)) {
                t.feature=Town;
                t.owner=v.id;
                v.cities.push_back(a.site);
                if(v.cities.size()==2) v.second_city=round;
                v.population++;
                v.supply-=settlement_cost;
            } else {
                // A failed expedition reveals only that this site is blocked.
                // Don't infer the owner or copy its hidden world tile.
                v.blocked.set(a.site);
            }
        }
        if(a.heading>=0 && a.heading<6) {
            int dest=geometry.adjacent[v.scout][a.heading];
            if(dest>=0 && world.tiles[dest].land!=Sea) {
                v.scout=dest;
                v.heading=a.heading;
            }
        }
        auto& t=world.tiles[v.scout];
        if(t.feature==Shrine) {
            t.feature=Empty;
            v.supply+=5;
            invite(v,Ritual);
        } else if(t.feature==Camp && v.guards>0) {
            t.feature=Empty;
            v.cleared++;
            invite(v,Vanguard);
            for(int i=0;i<camps;i++)
                if(world.bases[i]==v.scout) cancel(patrols[i]);
        }
    }

    // A camp probes its neighbourhood, then grants the target a warning window.
    // Patrol travel is a timer, not a simulation of the commercial game's units.
    void advance_patrols() {
        for(int i=0;i<camps;i++) {
            int base=world.bases[i];
            if(world.tiles[base].feature!=Camp) continue;
            Patrol& r=patrols[i];
            if(r.due>round) continue;
            if(r.target<0) {
                if((round+i)%5!=0) continue;
                int range=10;
                for(auto& v:players) {
                    int d=nearest(v.cities,base);
                    if(d<range) { range=d; r.target=v.id; }
                }
                if(r.target>=0) {
                    players[r.target].warnings++;
                    r.due=round+2+range/2;
                }
                continue;
            }
            auto& v=players[r.target];
            int force=1+(round>=26)+(round>=46);
            int spent=std::min(force,v.guards);
            v.guards-=spent;
            v.losses+=spent;
            v.raids++;
            if(spent+(v.order==Vanguard)<force) {
                v.breaches++;
                v.supply=std::max(0,v.supply-10);
                v.food=0;
            }
            cancel(r);
            r.due=round+8;
        }
    }

    void grow(Player& v) const {
        int n=int(v.cities.size()), fields=0, hills=0;
        for(int c:v.cities) {
            fields+=world.tiles[c].land==Plain;
            hills+=world.tiles[c].land==Ridge;
        }
        v.food+=n+fields+(v.order==Ritual?2:0);
        if(v.food>=10+v.population) {
            v.food-=10+v.population;
            v.population++;
        }
        v.supply+=2+n+hills+v.population/3+std::min(2,v.contacts)
                    +(v.order==Trade?2:0);
        v.knowledge+=v.population+(v.order==Inquiry?2*n:0);
    }

    void step(Policy style) {
        round++;
        std::array<Action,majors> actions;
        // All players submit from the previous end-of-round observation.
        for(int i=0;i<majors;i++)
            actions[i]=decide(players[i],i==0?style:Policy(i%3));
        for(int j=0;j<majors;j++) {
            int i=(round+j)%majors;
            execute(players[i],actions[i]);
        }
        advance_patrols();
        for(auto& v:players) {
            grow(v);
            v.round=round;
            observe(v);
        }
    }
};
} // namespace lab
