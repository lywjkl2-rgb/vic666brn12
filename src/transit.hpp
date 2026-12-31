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
inline Expedition dispatch(const Player& v,int goal,int source=-1,bool avoid_foreign=false) {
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
            if(avoid_foreign && q!=goal && v.memory[q].owner>=0 && v.memory[q].owner!=v.id) continue;
            visited.set(q);
            parent[q]=p;
            queue[count++]=q;
        }
    }
    return {};
}

// Estimate discovery gain from the known mask, never from hidden terrain.
// Search a few steps beyond the nearest frontier, and prefer a broad view.
inline int explore_frontier(const Player& v) {
    std::bitset<cells> seen;
    std::array<int,cells> queue, heading, depth;
    int count=1, best=-1, direction=-1, stop=cells;
    queue[0]=v.scout;
    depth[0]=0;
    seen.set(v.scout);
    for(int i=0;i<count;i++) {
        int p=queue[i];
        if(depth[i]>stop) break;
        bool frontier=false;
        for(int j=0;j<6;j++) {
            int d=(v.heading+j)%6, q=geometry.adjacent[p][d];
            if(q<0 || seen[q]) continue;
            if(!v.known[q]) { frontier=true; continue; }
            if(v.memory[q].land==Sea) continue;
            seen.set(q);
            queue[count]=q;
            depth[count]=depth[i]+1;
            heading[count++]=i?heading[i]:d;
        }
        if(!i || !frontier) continue;
        stop=std::min(stop,depth[i]+2);
        int gain=0;
        for(int q:geometry.sight[p]) gain+=!v.known[q];
        int score=(gain*6+(heading[i]==v.heading?4:0))/(depth[i]+1);
        if(score>best) { best=score; direction=heading[i]; }
    }
    return direction;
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
