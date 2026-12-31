#pragma once
#include "war.hpp"
#include <optional>

namespace lab {
// Public decision parameters for one faction. No scenario seed,
// evaluation results or engine-owned state crosses the policy boundary.
struct Strategy {
    int declare_at=1, recruit_at=1, reserve=0, army_limit=max_squads;
    int defense_range=width+height, science_pct=100;
    Policy opening=Policy::Adaptive;

    Orders orders(const Player& v, Intervention change=Intervention::None) const {
        const int towns=int(v.cities.size());
        auto o=plan_war(v,Policy::Adaptive,false,towns>=declare_at,defense_range);
        if(o.muster_at<0) return o;
        int active=0;
        for(const auto& u:v.troops) active+=u.hp>0;
        bool peacetime=!v.wars.any();
        int minimum=change==Intervention::Army?1:recruit_at;
        bool delay=peacetime && (towns<minimum || active>=army_limit);
        bool save=o.danger<0 && towns<max_cities && v.settler.pos<0 &&
                  v.supply<muster_cost+reserve;
        if(delay || save) {
            o.reserving=true;
            o.muster_at=-1;
        }
        return o;
    }

    // Round the cumulative quota in acquisition order; e.g. 50% alternates.
    bool science_city(int index) const {
        return ((index+1)*science_pct+50)/100 > (index*science_pct+50)/100;
    }
};
} // namespace lab
