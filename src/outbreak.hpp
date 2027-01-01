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
// The four-city opportunity is checked before any declaration is resolved.
// No simulated alternate action is executed or sent to the other players.
struct DeclarationLog {
    int opportunity=0, troops=0, wars=0, supply=0, range=0;
    int first_towns=0, opening_army=0;
    bool follow=false;
    int first_target=0, next_four=0, next_target=0, next_wars=0;
    int sent_four=0, next_sent=0;

    static int army(const Player& v) {
        return int(std::count_if(v.troops.begin(),v.troops.end(),[](auto& u){return u.hp>0;}));
    }
    void observe(const Player& v,const auto& plan,Intervention active,const auto& order,int turn) {
        if(!first_towns && order.declare_on>=0) first_towns=int(v.cities.size());
        if(follow && order.declare_on>=0) {
            sent_four+=v.cities.size()==4;
            if(opportunity && !next_sent) next_sent=turn;
        }
        if(v.cities.size()!=4 || (opportunity && (!follow || next_four))) return;
        auto early=plan;
        early.declare_at=4;
        const auto candidate=plan.declare_at==4 ? order : early.orders(v,active);
        if(candidate.declare_on<0) return;
        if(opportunity) {
            next_four=turn;
            next_target=candidate.declare_on;
            next_wars=int(v.wars.count());
            return;
        }
        first_target=candidate.declare_on;
        opportunity=turn;
        troops=army(v);
        wars=int(v.wars.count());
        supply=v.supply;
        range=nearest(v.cities,candidate.objective);
    }
    void write(std::ostream& out) const {
        for(int x:{opportunity,troops,wars,supply,range,first_towns,opening_army}) out<<','<<x;
    }
};
} // namespace lab
