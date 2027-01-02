#pragma once
#include "policy.hpp"
#include <cmath>

namespace lab {
// Experimental local culture model. Neither the speed adjustment nor the
// rounding/selection rules have been verified against a running game.
inline int plot_cost(int paid) {
    static const auto costs=[] {
        std::array<int,91> table{};
        for(int i=0;i<=90;++i) table[i]=int(std::ceil(5+3*std::pow(i,1.3)));
        return table;
    }();
    return costs.at(paid);
}

struct Territory {
    // A plot belongs to exactly one city. Tile::owner remains reserved for
    // city centres, so troops cannot besiege and merchants cannot visit fields.
    struct CityLand {
        int center, credit=0, paid=0;
        std::vector<int> plots{};
    };
    std::vector<int16_t> parent;
    std::vector<CityLand> cities;
    bool growth=false;
    int disputes=0, foreign_disputes=0, captures=0, transferred=0;
    std::array<int,6> gains{};
    std::array<std::array<int,3>,majors> completed{};
    bool active() const { return !parent.empty(); }
    bool free(int p) const { return !active() || parent[p]<0; }
    int owner(const World& w,int p) const {
        return parent[p]<0 ? -1 : w.tiles[parent[p]].owner;
    }

    static void publish(Player& v,int c,int p) {
        v.owned.push_back(p);
        v.borders[p]={int8_t(v.id),int8_t(distance(c,p))};
    }
    void claim(CityLand& land,Player& v,int p) {
        if(!free(p)) throw std::logic_error("duplicate plot");
        parent[p]=land.center;
        land.plots.push_back(p);
        publish(v,land.center,p);
    }
    void found(const World& w,Player& v,int c) {
        auto& land=cities.emplace_back(CityLand{c});
        claim(land,v,c);
        for(int p:geometry.adjacent[c])
            if(p>=0 && free(p) && w.tiles[p].feature==Empty) claim(land,v,p);
    }
    void enable(const World& w,std::array<Player,majors>& players,int mode) {
        if(active() || mode<0 || mode>3) throw std::invalid_argument("border mode");
        parent.assign(cells,-1);
        growth=mode>0;
        for(auto& v:players) {
            v.borders.resize(cells);
            v.resort_radius=std::max(1,mode);
            for(int c:v.cities) found(w,v,c);
        }
    }
    void transfer(int c,Player& from,Player& to) {
        ++captures;
        std::erase_if(from.owned,[&](int p) {
            if(parent[p]!=c) return false;
            ++transferred;
            from.borders[p]={int8_t(to.id),-1};
            publish(to,c,p);
            from.lose_plot(p);
            return true;
        });
    }

    // Automatic expansion is settled by the engine. No bid, rejected
    // candidate, hidden owner or hidden terrain is sent to a strategy.
    int next(const World& w,const CityLand& land) const {
        int best=-1, cost=1000;
        for(int a:land.plots) for(int p:geometry.adjacent[a]) {
            if(p<0 || !free(p) || w.tiles[p].feature!=Empty) continue;
            int d=distance(land.center,p);
            int score=100*d+25*(w.tiles[p].land==Sea);
            if(d<=5 && score<cost) { best=p; cost=score; }
        }
        return best;
    }

    struct Bid { int plot, city, surplus; bool foreign; };
    std::vector<Bid> bids;
    template<class Income>
    void expand(const World& w,std::array<Player,majors>& players,int turn,Income income) {
        if(!growth) return;
        bids.clear();
        // Freeze claims until all cities have proposed. Rotate priority on
        // exact ties. Only the winner pays; the others can try next turn.
        int n=int(cities.size());
        for(int j=0;j<n;++j) {
            int i=(j+turn)%n;
            auto& land=cities[i];
            land.credit+=income(land.center);
            int surplus=land.credit-plot_cost(land.paid);
            if(surplus<0) continue;
            int p=next(w,land);
            if(p<0) continue;
            auto it=std::find_if(bids.begin(),bids.end(),[&](auto& b){return b.plot==p;});
            if(it==bids.end()) bids.push_back({p,i,surplus,false});
            else {
                ++disputes;
                if(owner(w,land.center)!=owner(w,cities[it->city].center) && !it->foreign) {
                    ++foreign_disputes;
                    it->foreign=true;
                }
                if(surplus>it->surplus) { it->city=i; it->surplus=surplus; }
            }
        }
        for(auto b:bids) {
            auto& land=cities[b.city];
            claim(land,players[owner(w,land.center)],b.plot);
            ++gains[distance(land.center,b.plot)];
            ++land.paid;
            land.credit=b.surplus;
        }
    }
};
}
