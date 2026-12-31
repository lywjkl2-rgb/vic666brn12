#pragma once
#include "opportunity.hpp"

namespace lab {
// Two independent switches: bit 0 for our seat, bit 1 for the other seven.
// Each seat reads only its own observations, history and fixed policy.
struct JointRun final : CivilianPolicy {
    std::array<OpportunityRun,majors> seats{};

    JointRun(int mode,int end,bool facilities) {
        for(int i=0;i<majors;++i) {
            auto& seat=seats[i];
            seat.end=i==0?end:0;
            seat.allow_joint=mode & (i==0?1:2);
            seat.intervene=i==0 && facilities;
            if(seat.intervene)
                for(auto& rule:seat.rules) rule.voters.fill({0,-1,false});
        }
    }

    bool handles(int) const override { return true; }
    void choose(const Player& v,Policy style,int turn,Action& a) override {
        seats[v.id].choose(v,style,turn,a);
    }
    void executed(const Player& v,int turn) override {
        seats[v.id].executed(v,turn);
    }
    void write(std::ostream& out) const {
        for(int i=0;i<majors;++i)
            out<<','<<seats[i].rich<<','<<seats[i].completed;
    }
};
} // namespace lab
