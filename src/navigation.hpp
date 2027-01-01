#pragma once
#include "transit.hpp"

namespace lab {
// Independent mobility assumptions using the simulator's existing science tiers.
constexpr int coast_science=180, ocean_science=900;

inline bool known_coast(const Player& v,int p) {
    if(p<0 || !v.known[p] || v.memory[p].land!=Sea) return false;
    for(int q:geometry.adjacent[p])
        if(q>=0 && v.known[q] && v.memory[q].land!=Sea) return true;
    return false;
}

// One expedition for the home scout. The only input is our observation history.
// Course persists over open water. Arrival on land restores normal land scouting.
struct Navigation {
    bool enabled=false;
    int course=-1;
    bool crossed_water=false, landed=false;
    int embark=0, ocean=0, sea_steps=0;

    bool can_enter(const Player& v,int p) const {
        if(p<0 || p>=cells || !v.known[p]) return false;
        if(v.memory[p].land!=Sea) return true;
        return enabled && !landed && (v.knowledge>=ocean_science ||
               (v.knowledge>=coast_science && known_coast(v,p)));
    }

    // Path to the nearest observed shore. Never search unseen tiles.
    static int to_water(const Player& v) {
        std::array<int,cells> queue,first;
        std::bitset<cells> seen;
        int n=1;
        queue[0]=v.scout;
        seen.set(v.scout);
        for(int i=0;i<n;++i) {
            for(int j=0;j<6;++j) {
                int d=(v.heading+j)%6,p=geometry.adjacent[queue[i]][d];
                if(p<0 || seen[p] || !v.known[p]) continue;
                int direction=i?first[i]:d;
                if(v.memory[p].land==Sea) return direction;
                seen.set(p);
                first[n]=direction;
                queue[n++]=p;
            }
        }
        return -1;
    }

    int direction(const Player& v,int fallback) {
        if(!enabled || landed || v.knowledge<coast_science || v.scout_wait) return fallback;
        if(v.memory[v.scout].land!=Sea) {
            int d=to_water(v);
            return d<0?fallback:d;
        }
        bool open=v.knowledge>=ocean_science;
        if(open && course<0) {
            // Head east or west, away from the bulk of the visible coastline.
            int east=geometry.adjacent[v.scout][0],west=geometry.adjacent[v.scout][3],bias=0;
            for(int q:geometry.sight[v.scout])
                if(v.known[q] && v.memory[q].land!=Sea) bias+=distance(east,q)-distance(west,q);
            course=bias>=0?0:3;
        }
        int best=-10000,heading=-1;
        for(int d=0;d<6;++d) {
            int p=geometry.adjacent[v.scout][d];
            if(!can_enter(v,p)) continue;
            if(v.memory[p].land!=Sea && !crossed_water) continue;
            int score=d==v.heading?3:0;
            for(int q:geometry.sight[p]) score+=!v.known[q];
            if(open) {
                if(v.memory[p].land!=Sea) score+=200;
                int delta=std::abs(d-course);
                score+=delta==0?48:delta==1 || delta==5?24:0;
                // Avoid circling the polar map edge without finding land.
                int y=v.scout/width;
                if((y<height/4 && p/width>y) || (y>=3*height/4 && p/width<y)) score+=30;
            }
            if(score>best) { best=score; heading=d; }
        }
        return heading;
    }

    void moved(const Player& v,int dest,int turn) {
        if(v.memory[dest].land==Sea) {
            if(!embark) embark=turn;
            ++sea_steps;
        } else if(crossed_water) landed=true;
    }

    // After movement all neighbors are visible. No guesses about coastlines
    // behind hills are used to record the first true ocean tile.
    void observed(const Player& v,int turn) {
        if(!v.eliminated && v.memory[v.scout].land==Sea && !known_coast(v,v.scout)) {
            crossed_water=true;
            if(!ocean) ocean=turn;
        }
    }
};
} // namespace lab
