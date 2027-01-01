#pragma once
#include "transit.hpp"
#include "outbreak.hpp"
#include <ostream>

namespace lab {
// Record the same capital throughout a game, including changes of objective
// and captures reversed before the next observation. Never read by a policy.
struct FieldLog {
    int target=-1, selected=0, route=0, adjacent=0, siege=0, taken=0, lost=0, retaken=0;
    int target_turns=0, disconnected=0, attack_turns=0, defense_turns=0, muster_turns=0;
    int group_turns=0, retreat_turns=0, hold_turns=0, reserve_turns=0;
    int attempts=0, blocked=0, displaced=0, no_bypass=0, diversions=0;
    int first_declaration=0;
    OutbreakLog* outbreak=nullptr;
    DeclarationLog* declaration=nullptr;
    int first_muster=0, first_peace_muster=0, peace_towns=0, peace_count=0;
    int first_four=0, combined_turn=0, combined_supply=0;

    void record_muster(int turn,bool peaceful,int towns) {
        ++muster_turns;
        if(!first_muster) first_muster=turn;
        if(!peaceful) return;
        ++peace_count;
        if(!first_peace_muster) {
            first_peace_muster=turn;
            peace_towns=towns;
        }
    }
    void write_recruit(std::ostream& out) const {
        for(int value:{first_muster,muster_turns,first_peace_muster,peace_towns,peace_count,
                       first_four,combined_turn,combined_supply}) out<<','<<value;
    }
    int paid=0, towns50=-1, pop50=-1;
    std::bitset<cells> occupied, previously_lost;
    int reversals=0, recoveries=0;

    void decision(const Player& v,int p,int turn,bool defending) {
        if(target<0 && p>=0 && v.memory[p].feature==Capital) { target=p; selected=turn; }
        if(target<0 || taken) return;
        for(auto u:v.troops)
            if(u.hp && distance(u.pos,target)==1 && !adjacent) adjacent=turn;
        if(p!=target) return;
        target_turns++;
        diversions+=defending;
        if(dispatch(v,target).pos<0) disconnected++;
        else {
            if(!route) route=turn;
            if(dispatch(v,target,-1,true).pos<0) no_bypass++;
        }
    }
    void assault(int p,int turn) {
        if(p==target && !siege) siege=turn;
    }
    void transfer(int p,int from,int to,int turn) {
        if(to==0) {
            if(previously_lost[p]) recoveries++;
            occupied.set(p);
            if(p==target) {
                if(!taken) taken=turn;
                else if(lost && !retaken) retaken=turn;
            }
        }
        if(from==0) {
            if(occupied[p]) reversals++;
            occupied.reset(p);
            previously_lost.set(p);
            if(p==target && taken && !lost) lost=turn;
        }
    }
    void write(std::ostream& out) const {
        for(int n:{selected,route,adjacent,siege,taken,lost,retaken,target_turns,disconnected,
                   attack_turns,defense_turns,muster_turns,group_turns,retreat_turns,hold_turns,
                   reserve_turns,paid,towns50,pop50,reversals,recoveries,attempts,blocked,displaced,no_bypass,diversions}) out<<','<<n;
    }
};
} // namespace lab
