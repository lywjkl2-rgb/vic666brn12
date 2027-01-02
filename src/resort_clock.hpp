#pragma once
#include "campaign.hpp"

namespace lab {
// Post-game diagnostics only. Turn zero denotes a milestone never reached.
struct ResortClock {
    struct Record {
        int radio=0, land=0, ready=0, start=0, built=0;
        int output=0, producing=0, project=0, launch=0, lost=0;
        int shore=0, flat=0, appeal=0;
    };
    std::array<Record,majors> records{};

    void before(const Game& game) {
        for(const auto& v:game.players) {
            auto& r=records[v.id];
            if(v.eliminated || r.ready || (r.land && v.knowledge<resort_science)) continue;
            // A site alone can exist long before research. Recheck after
            // unlock: it might be occupied by a regular improvement by then.
            bool found=false;
            for(int c:v.cities) {
                for(int p:geometry.adjacent[c]) {
                    if(p<0 || !v.known[p] || v.memory[p].land==Sea) continue;
                    if(v.knowledge>=resort_science) {
                        if(!r.shore) {
                            const auto& ring=geometry.adjacent[p];
                            if(std::any_of(ring.begin(),ring.end(),[&](int q) {
                                return q>=0 && v.known[q] && v.memory[q].land==Sea;
                            })) r.shore=game.round+1;
                        }
                        const auto site=beach(v,p);
                        if(site.coastal && !r.flat) r.flat=game.round+1;
                        if(site.eligible() && !r.appeal) r.appeal=game.round+1;
                        if(!site.eligible() || v.improved[p] || v.resorts[p]) continue;
                    } else if(!vacant_beach(v,p)) continue;
                    found=true;
                    if(!r.land) r.land=game.round+1;
                    if(v.knowledge>=resort_science) r.ready=game.round+1;
                    break;
                }
                if(found) break;
            }
        }
    }

    void after(const Campaign& match) {
        const auto& g=match.game;
        for(const auto& v:g.players) {
            auto& r=records[v.id];
            const int turn=g.round;
            // Combat can remove the city after the builder has acted.
            if(!r.start && v.resort_starts) r.start=turn;
            if(!r.built && v.resort_completions) r.built=turn;
            if(v.eliminated) { r.lost=v.eliminated; continue; }
            if(!r.radio && v.knowledge>=resort_science) r.radio=turn;
            if(match.tourism.sources[v.id].coast>0) {
                if(!r.output) r.output=turn;
                ++r.producing;
            }
            if(!r.launch && v.launches) r.launch=turn;
            if(!r.project && (r.launch || std::any_of(v.cities.begin(),v.cities.end(),
                [&](int p){return g.conflict.industry[p].project==Project::Launch;})))
                r.project=turn;
        }
    }

    static void header(std::ostream& out) {
        for(int i=0;i<majors;++i)
            for(auto name:{"radio","land","ready","start","complete","output","producing","project","launch","lost"})
                out<<','<<name<<i;
        for(int i=0;i<majors;++i)
            out<<",shore"<<i<<",flat"<<i<<",appeal"<<i;
    }
    void write(std::ostream& out) const {
        for(const auto& r:records)
            out<<','<<r.radio<<','<<r.land<<','<<r.ready<<','<<r.start<<','<<r.built
               <<','<<r.output<<','<<r.producing<<','<<r.project<<','<<r.launch<<','<<r.lost;
        for(const auto& r:records)
            out<<','<<r.shore<<','<<r.flat<<','<<r.appeal;
    }
};
}
