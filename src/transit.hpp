#pragma once
#include "policy.hpp"

namespace lab {
inline int travel_time(Land land) { return land==Plain?1:2; }

// A second-ring tile is visible if any shortest ray has a clear midpoint.
inline bool sightline(const World& world,int from,int to) {
    int d=distance(from,to);
    if(d<=1) return true;
    if(d>2) return false;
    if(world.tiles[from].land==Ridge) return true;
    for(int m:geometry.adjacent[from])
        if(m>=0 && distance(m,to)==1 && world.tiles[m].land!=Ridge) return true;
    return false;
}

// Multi-source BFS through observed land only. A route is planned once, at dispatch.
// The travel cost affects arrival time, not the shortest-hop routing criterion.
inline Expedition dispatch(const Player& v,int goal,int source=-1) {
    if(goal<0 || goal>=cells || !v.known[goal]) return {};
    std::bitset<cells> visited;
    std::array<int,cells> parent, queue;
    int count=0;
    if(source>=0) {
        visited.set(source);
        parent[source]=-1;
        queue[count++]=source;
    } else for(int p:v.cities) {
        visited.set(p);
        parent[p]=-1;
        queue[count++]=p;
    }
    for(int i=0;i<count;i++) {
        int p=queue[i];
        if(p==goal) {
            Expedition trip;
            while(parent[p]!=-1) {
                trip.route.push_back(p);
                p=parent[p];
            }
            trip.pos=p;
            return trip;
        }
        for(int q:geometry.adjacent[p]) {
            if(q<0 || visited[q] || !v.known[q] || v.memory[q].land==Sea) continue;
            visited.set(q);
            parent[q]=p;
            queue[count++]=q;
        }
    }
    return {};
}

enum class Phase { Search, Return, Muster, Assault, Rest };
struct Patrol {
    Phase phase=Phase::Rest;
    int due=0, direction=0, pos=-1, target=-1, cursor=0, length=0;
    // A raid must follow the scout's traversable path back to its sighting.
    std::array<int,9> trail{};
    bool operator==(const Patrol&) const = default;
    void rest(int until) {
        *this=Patrol{};
        due=until;
    }
    void search(const World& world,int base,int index,int turn) {
        if(pos<0) {
            pos=trail[0]=base;
            direction=(index+turn/5)%6;
            phase=Phase::Search;
        }
        for(int q:geometry.sight[pos]) {
            auto& t=world.tiles[q];
            if((t.feature==Capital || t.feature==Town) && sightline(world,pos,q)) {
                target=q;
                phase=Phase::Return;
                cursor=length;
                return;
            }
        }
        if(length+1<int(trail.size())) {
            for(int offset:{0,1,5,2,4,3}) {
                int d=(direction+offset)%6, q=geometry.adjacent[pos][d];
                if(q<0 || world.tiles[q].land==Sea ||
                   std::find(trail.begin(),trail.begin()+length+1,q)!=trail.begin()+length+1)
                    continue;
                pos=trail[++length]=q;
                direction=d;
                due=turn+travel_time(world.tiles[q].land);
                return;
            }
        }
        rest(turn+3);
    }
};
} // namespace lab
