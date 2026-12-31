#pragma once
#include <algorithm>
#include <array>
#include <cstdint>
#include <stdexcept>
#include <vector>

namespace lab {
constexpr int width=84, height=54, cells=width*height, majors=8, minors=12;
constexpr int camps=32, shrines=24, springs=16;
enum Land { Sea, Plain, Grove, Ridge };
enum Feature { Empty, Capital, Town, League, Camp, Shrine, Spring };
struct Tile {
    Land land=Sea;
    Feature feature=Empty;
    int owner=-1;
    bool operator==(const Tile&) const = default;
};

// The map wraps east-west. Odd rows are offset half a hex to the right.
inline int tile(int x, int y) {
    return y<0 || y>=height ? -1 : y*width+(x+width)%width;
}
inline int distance(int a, int b) {
    int dx=std::abs(2*(a%width-b%width)+(a/width%2)-(b/width%2));
    dx=std::min(dx,2*width-dx);
    int dy=std::abs(a/width-b/width);
    return std::max(dy,(dx+dy)/2);
}

struct Geometry {
    std::array<std::array<int,6>,cells> adjacent{};
    std::array<std::vector<int>,cells> sight{};
    Geometry() {
        for (int p=0; p<cells; ++p) {
            int x=p%width,y=p/width,r=x+(y&1);
            adjacent[p]={tile(x+1,y),tile(r,y+1),tile(r-1,y+1),
                         tile(x-1,y),tile(r-1,y-1),tile(r,y-1)};
            for (int j=y-2;j<=y+2;j++)
                for (int i=x-2;i<=x+2;i++) {
                    int q=tile(i,j);
                    if(q>=0 && distance(p,q)<=2) sight[p].push_back(q);
                }
        }
    }
};
inline const Geometry geometry;

// Only the world generator has an RNG. Decisions never receive its state or seed.
struct Random {
    uint64_t state;
    uint64_t next() {
        uint64_t v=(state+=0x9e3779b97f4a7c15ULL);
        v=(v^(v>>30))*0xbf58476d1ce4e5b9ULL;
        v=(v^(v>>27))*0x94d049bb133111ebULL;
        return v^(v>>31);
    }
    int pick(int n) { return int(next()%n); }
};

struct World {
    std::array<Tile,cells> tiles{};
    std::array<int,majors> starts{};
    std::array<int,camps> bases{};
    explicit World(uint64_t seed,int rotation=0) {
        Random rng{seed};
        // Two independent belts of land. Each coastline wanders with latitude.
        for(int k=0;k<2;k++) {
            int center=width/4+k*width/2, offset=0, size=12;
            for(int y=2;y<height-2;y++) {
                offset=std::clamp(offset+rng.pick(5)-2,-5,5);
                size=std::clamp(size+rng.pick(5)-2,9,15);
                int half=std::min({size,y+2,height+1-y});
                for(int x=-half;x<=half;x++) {
                    int roll=rng.pick(10);
                    tiles[tile(center+offset+x,y)].land=roll<5?Plain:roll<8?Grove:Ridge;
                }
            }
        }
        // Shuffle seats independently of the policy to avoid a permanent
        // corner start for the measured player.
        std::array<int,majors> sectors{};
        for(int i=0;i<majors;i++) {
            sectors[i]=i;
            std::swap(sectors[i],sectors[rng.pick(i+1)]);
        }
        std::vector<int> places;
        auto place=[&](Feature f,int gap,int owner=-1) {
            for(int i=0;i<20000;i++) {
                int p=rng.pick(cells);
                if(tiles[p].land==Sea || tiles[p].feature!=Empty) continue;
                if(f==Capital && (p%width/(width/2)!=sectors[owner]%2 ||
                    p/width/(height/4+1)!=sectors[owner]/2)) continue;
                if(std::any_of(places.begin(),places.end(),
                    [&](int q){return distance(p,q)<gap;})) continue;
                tiles[p].feature=f;
                tiles[p].owner=owner;
                places.push_back(p);
                return p;
            }
            throw std::runtime_error("placement exhausted");
        };
        for(int i=0;i<majors;i++) starts[i]=place(Capital,9,i);
        // Rotate identities only after all capitals have been placed.
        if(rotation<0 || rotation>=majors) throw std::invalid_argument("invalid rotation");
        std::rotate(starts.begin(),starts.begin()+rotation,starts.end());
        for(int i=0;i<majors;i++) tiles[starts[i]].owner=i;
        for(int i=0;i<minors;i++) place(League,5);
        for(int& p:bases) p=place(Camp,4);
        for(int i=0;i<shrines;i++) place(Shrine,3);
        for(int i=0;i<springs;i++) place(Spring,3);
    }
};
} // namespace lab
