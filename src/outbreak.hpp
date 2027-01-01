#pragma once
#include "policy.hpp"
#include <ostream>

namespace lab {
// Review only. Match every declaration to the pair that entered war, even
// when the opposite command already succeeded earlier in the resolution loop.
struct OutbreakLog {
    int first_out=0, first_in=0, opening=0, opponents=0;
    int own=0, incoming=0, reciprocal=0, first_multi=0;
    int sent50=0, received50=0, failed_out50=0, failed_in50=0;
    int starts50=0, mutual50=0;

    void record(int turn, std::bitset<majors> before, std::bitset<majors> after,
                const auto& orders) {
        std::bitset<majors> sent, received;
        if(orders[0].declare_on>=0) sent.set(orders[0].declare_on);
        for(int i=1;i<majors;++i)
            if(orders[i].declare_on==0) received.set(i);
        if(!first_out && sent.any()) first_out=turn;
        if(!first_in && received.any()) first_in=turn;

        auto started=after & ~before;
        auto both=started & sent & received;
        if(!opening && started.any()) {
            opening=turn;
            opponents=int(started.count());
            own=int((sent & started).count());
            incoming=int((received & started).count());
            reciprocal=int(both.count());
        }
        if(!first_multi && after.count()>1) first_multi=turn;
        if(turn<=50) {
            sent50+=int(sent.count());
            received50+=int(received.count());
            failed_out50+=int((sent & ~started).count());
            failed_in50+=int((received & ~started).count());
            starts50+=int(started.count());
            mutual50+=int(both.count());
        }
    }
    void write(std::ostream& out) const {
        for(int x:{first_out,first_in,opening,opponents,own,incoming,reciprocal,first_multi,
                   sent50,received50,failed_out50,failed_in50,starts50,mutual50}) out<<','<<x;
    }
};
} // namespace lab
