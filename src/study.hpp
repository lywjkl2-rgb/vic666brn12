#pragma once
#include "campaign.hpp"
#include <ostream>

namespace lab {
// Evaluation only. The engine and all policies have no reference to this object.
struct CapitalAudit {
    std::array<int,majors> peak{};
    std::bitset<majors> ready;
    static int known_capitals(const Player& v) {
        int n=0;
        for(int p:v.discovered)
            if(v.memory[p].feature==Capital && (p%width<width/2)==(v.home%width<width/2)) n++;
        return n;
    }
    CapitalAudit() { peak.fill(1); }
    void sample(const Game& game) {
        for(const auto& v:game.players) {
            int held=held_capitals(v);
            peak[v.id]=std::max(peak[v.id],held);
            if(held>=3 && !ready[v.id] && known_capitals(v)==4) ready.set(v.id);
        }
    }
    void write(std::ostream& out,const Game& game) const {
        int all_seen=0,two=0,three=0,four=0,first_seen=0,first_peak=0;
        for(const auto& v:game.players) {
            int seen=known_capitals(v);
            all_seen+=seen==majors/2;
            two+=peak[v.id]>=2;
            three+=peak[v.id]>=3;
            four+=peak[v.id]>=4;
            if(v.id==0) { first_seen=seen; first_peak=peak[v.id]; }
        }
        out<<','<<first_seen<<','<<first_peak<<','<<all_seen<<','<<two<<','<<three<<','<<four<<','<<ready.count();
    }
};
} // namespace lab
