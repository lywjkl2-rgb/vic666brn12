#pragma once
#include "expansion.hpp"

namespace lab {
constexpr const char* mobilize_names[]={
    "turn","population","supply","facilities","settler","builder","guards",
    "barbarians","raids","sites","quality","hills","explored","army","rivals",
    "nearby","target_distance","contacts","fallen","culture"
};
using MobilizeView=std::array<int,std::size(mobilize_names)>;

struct Mobilize final : TrainingPolicy {
    ChoicePolicy policy{};
    MobilizeView view{};
    int choice=0; // zero means neither threshold has affected any order yet

    void decide(const Player& v, Strategy& plan, Intervention active, int turn) override {
        if(choice || v.eliminated || v.wars.any() || v.cities.size()!=4) return;
        Strategy now=plan, later=plan;
        now.recruit_at=4;
        later.recruit_at=5;
        const auto order=now.orders(v,active);
        if(order.muster_at<0 || later.orders(v,active).muster_at>=0) return;

        // Only remembered land and cities, our own units and visible contacts.
        const auto x=expansion_view(v);
        int army=0, nearby=0;
        for(const auto& u:v.troops) army+=u.hp>0;
        for(const auto& r:v.rivals) nearby+=nearest(v.cities,r.pos)<=4;
        view={turn,v.population,v.supply,v.improvements,v.settler.pos>=0,v.builder>=0,
              v.guards,v.warnings,v.raids,x[11],x[12],x[14],int(v.discovered.size()),
              army,int(v.rivals.size()),nearby,nearest(v.cities,order.objective),
              v.contacts,v.fallen,v.culture};
        choice=policy.alternate(view)?5:4;
        plan.recruit_at=choice;
    }
};
} // namespace lab
