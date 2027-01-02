#pragma once
#include "policy.hpp"

namespace lab {
// The four additional arms separate site eligibility, yield, and a paid build.
enum class CoastMode { Legacy, Threshold, Appeal, BuiltFixed, BuiltAppeal };
constexpr int resort_science=3200, resort_min=4;
inline bool builds_resorts(CoastMode mode) {
    return mode==CoastMode::BuiltFixed || mode==CoastMode::BuiltAppeal;
}

struct Beach {
    bool coastal=false;
    int appeal=0;
    bool eligible() const { return coastal && appeal>=resort_min; }
};

// Estimate only from known terrain and our own facilities. Ridge is a hill,
// not a mountain. An improved hill stands in for a mine.
inline Beach beach(const Player& v,int p) {
    Beach site;
    if(p<0 || p>=cells || !v.known[p] || v.memory[p].land!=Plain ||
       v.memory[p].feature!=Empty) return site;
    for(int q:geometry.adjacent[p]) {
        if(q<0 || !v.known[q]) continue;
        const auto& t=v.memory[q];
        if(t.land==Sea) { site.coastal=true; ++site.appeal; }
        if(t.land==Grove && t.feature!=Capital && t.feature!=Town && t.feature!=League)
            ++site.appeal;
        if(t.land==Ridge && v.improved[q]) --site.appeal;
        if(t.feature==Camp) --site.appeal;
    }
    return site;
}

// Keep the same order for adjacent plots. Additional plots are ordered by
// acquisition, and distance is measured from the owning city.
template<class Visit>
inline bool resort_sites(const Player& v,int radius,Visit visit) {
    for(int c:v.cities) for(int p:geometry.adjacent[c])
        if(p>=0 && v.local(p) && visit(p)) return true;
    if(radius>1) for(int p:v.owned) {
        int d=v.borders[p].ring;
        if(d>=2 && d<=radius && visit(p)) return true;
    }
    return false;
}

inline bool vacant_beach(const Player& v,int p) {
    return p>=0 && p<cells && !v.improved[p] && !v.resorts[p] &&
           (v.borders.empty()?nearest(v.cities,p)==1:
            (v.borders[p].ring>=1 && v.borders[p].ring<=v.resort_radius)) &&
           beach(v,p).eligible();
}

// Only use an idle builder and leave pending civilian orders alone.
inline int choose_resort(const Player& v,const Action& order) {
    if(v.eliminated || v.knowledge<resort_science || v.builder>=0 ||
       v.supply<builder_cost || order.work>=0 || order.recruit || order.site>=0) return -1;
    int best=resort_min-1, choice=-1;
    resort_sites(v,v.resort_radius,[&](int p) {
        if(v.improved[p] || v.resorts[p]) return false;
        const auto site=beach(v,p);
        if(site.coastal && site.appeal>best) {
            best=site.appeal;
            choice=p;
        }
        return false;
    });
    return choice;
}
} // namespace lab
