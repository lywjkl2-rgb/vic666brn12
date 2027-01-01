#pragma once
#include "campaign.hpp"

namespace lab {
// Scoring only. The two sectors identify the land belts of this generator,
// and are never passed to the navigator.
struct VoyageLog {
    int coast_ready=0,ocean_ready=0,overseas=0,fourth=0,ever100=0;
    size_t revealed=0;

    void sample(const Campaign& match) {
        const auto& g=match.game;
        const auto& v=g.players[0];
        int t=g.round;
        if(!v.eliminated) {
            if(!coast_ready && v.knowledge>=coast_science) coast_ready=t;
            if(!ocean_ready && v.knowledge>=ocean_science) ocean_ready=t;
            if(!overseas && v.memory[v.scout].land!=Sea &&
               (v.scout%width<width/2)!=(v.home%width<width/2)) overseas=t;
        }
        int count=int(match.tourism.met[0].count());
        if(t==100) ever100=count;
        if(!fourth && count>=4) fourth=t;
    }

    void frame(std::ostream& out,const Campaign& match) {
        const auto& v=match.game.players[0];
        out<<'['<<v.scout<<','<<v.knowledge<<','<<match.tourism.met[0].count()<<",[";
        bool comma=false;
        for(;revealed<v.discovered.size();++revealed) {
            int p=v.discovered[revealed];
            out<<(comma?",":"")<<'['<<p<<','<<v.memory[p].land<<']';
            comma=true;
        }
        out<<"]]";
    }
    static void header(std::ostream& out) {
        out<<",coast_ready,ocean_ready,embark,ocean,overseas,fourth,ever100,sea_steps";
    }
    void write(std::ostream& out,const Navigation& nav) const {
        for(int value:{coast_ready,ocean_ready,nav.embark,nav.ocean,overseas,fourth,ever100,nav.sea_steps})
            out<<','<<value;
    }
};
} // namespace lab
