#pragma once
#include "mobilize.hpp"

namespace lab {
constexpr const char* declare_names[]={"turn","army","wars","supply","range","rivals",
    "nearby","population","settler","explored","visible","health"};

// Called before any player submits orders. Start with B and commit once, at
// the first observation where the four-city plan would actually declare.
struct Declare final : TrainingPolicy {
    Mobilize training{};
    ChoicePolicy policy{};
    std::array<int,std::size(declare_names)> view{};
    int choice=0;
    bool once=false;

    Declare() { training.policy.voters.fill({0,-1,false}); } // fixed four-city recruitment

    void decide(const Player& v, Strategy& plan, Intervention active, int turn) override {
        // The first order is already resolved. Only restore the threshold,
        // including if we lost a city or are still fighting.
        if(once && choice && turn>view[0]) plan.declare_at=5;
        training.decide(v,plan,active,turn);
        if(choice || v.eliminated || v.cities.size()!=4) return;
        Strategy now=plan;
        now.declare_at=4;
        const auto order=now.orders(v,active);
        if(order.declare_on<0) return;
        int nearby=0, health=0, army=0;
        for(const auto& unit:v.troops) if(unit.hp>0) {
            health+=unit.hp;
            ++army;
        }
        for(const auto& rival:v.rivals) nearby+=nearest(v.cities,rival.pos)<=4;
        view={turn,army,int(v.wars.count()),v.supply,nearest(v.cities,order.objective),
              int(v.rivals.size()),nearby,v.population,v.settler.pos>=0,
              int(v.discovered.size()),int(v.visible[order.objective]),health};
        choice=policy.alternate(view)?4:5;
        plan.declare_at=choice;
    }
};
} // namespace lab
