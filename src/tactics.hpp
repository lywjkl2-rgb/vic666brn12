#pragma once
#include "war.hpp"

namespace lab {
enum class Doctrine { Baseline, Capitals, Group, Hold, Reserve, Budget, Develop };

inline bool advanced_scout(Doctrine d) {
    return d>=Doctrine::Capitals && d<=Doctrine::Reserve;
}
inline bool garrison(Doctrine d) {
    return d==Doctrine::Hold || d==Doctrine::Reserve;
}

inline Move march(const Player& v,int source,int goal,int declaration) {
    if(goal<0 || goal==source) return {};
    // A remembered neutral city cannot be used as a transit tile.
    auto trip=dispatch(v,goal,source,true);
    if(trip.route.empty()) return {};
    int q=trip.route.back(), owner=v.memory[q].owner;
    if(owner<0 || owner==v.id) return {q,-1};
    if(v.visible[q] && (v.wars[owner] || owner==declaration)) return {q,owner};
    return {};
}

// Only the first faction opts into this plan. A rally uses troop positions
// and remembered terrain. It does not inspect actual defenders under fog.
inline Orders field_orders(const Player& v,Policy style,Doctrine doctrine) {
    if(doctrine==Doctrine::Baseline) return plan_war(v,style);
    auto o=plan_war(v,style,advanced_scout(doctrine));
    if(doctrine==Doctrine::Develop && v.cities.size()<max_cities && !v.wars.any()) {
        Orders peaceful;
        peaceful.reserving=o.muster_at>=0;
        return peaceful;
    }
    if(doctrine==Doctrine::Capitals) return o;
    int goal=o.objective;
    if((doctrine==Doctrine::Reserve || doctrine==Doctrine::Budget) && o.muster_at>=0 && o.danger<0 &&
       v.cities.size()<max_cities && v.settler.pos<0 &&
       v.supply<muster_cost+settlement_cost) {
        o.muster_at=-1;
        o.reserving=true;
    }
    if(!advanced_scout(doctrine)) return o;
    int lead=-1;
    // There is no healing rule. Keep at most one wounded squad in reserve.
    int wounded=-1;
    for(int i=0;i<max_squads;i++) {
        int hp=v.troops[i].hp;
        if(hp>0 && hp<=2 && (wounded<0 || hp<v.troops[wounded].hp)) wounded=i;
    }
    std::bitset<cells> guarded;
    std::bitset<max_squads> fixed;
    for(int i=0;i<max_squads;i++) {
        auto u=v.troops[i];
        if(!u.hp) continue;
        if(garrison(doctrine) && !v.occupied_until.empty() && !guarded[u.pos] &&
           v.occupied_until[u.pos]>v.round) {
            o.moves[i]={};
            guarded.set(u.pos);
            o.holding=true;
            fixed.set(i);
            continue;
        }
        if(i==wounded) {
            fixed.set(i);
            if(u.wait) continue;
            auto back=dispatch(v,u.pos,-1,true);
            if(back.pos>=0) {
                o.moves[i]=march(v,u.pos,back.pos,-1);
                if(o.moves[i].destination>=0) o.retreating=true;
            }
            continue;
        }
        if(goal>=0 && (lead<0 || distance(u.pos,goal)<distance(lead,goal))) lead=u.pos;
    }
    if(lead<0 || o.danger>=0) {
        o.declare_on=-1;
        return o;
    }
    int together=0;
    for(int i=0;i<max_squads;i++) {
        auto u=v.troops[i];
        if(!fixed[i] && u.hp && distance(u.pos,lead)<=1) together++;
    }
    if(together<2) o.declare_on=-1;
    for(int i=0;i<max_squads;i++) {
        auto u=v.troops[i];
        if(!u.hp || u.wait || fixed[i]) continue;
        auto& move=o.moves[i];
        if(together>=2 && distance(u.pos,goal)==1 && v.visible[goal] &&
           (v.wars[v.memory[goal].owner] || o.declare_on==v.memory[goal].owner)) {
            move={goal,v.memory[goal].owner};
            continue;
        }
        if(move.attack_owner>=0 && v.wars[move.attack_owner]) continue;
        if(together<2) {
            o.grouping=true;
            move=march(v,u.pos,lead,-1);
        } else {
            move=march(v,u.pos,goal,o.declare_on);
        }
    }
    return o;
}

inline void log_orders(FieldLog& log,const Player& v,const Orders& o,int turn) {
    log.decision(v,o.objective,turn,o.danger>=0);
    log.defense_turns+=o.danger>=0;
    log.attack_turns+=o.objective>=0 && o.danger<0;
    log.group_turns+=o.grouping;
    log.retreat_turns+=o.retreating;
    log.hold_turns+=o.holding;
    log.reserve_turns+=o.reserving;
}
} // namespace lab
