#pragma once
#include "simulation.hpp"

namespace lab {
enum class Focus { Science, Culture };
constexpr int final_projects=8;
inline int technology(int knowledge) {
    return (knowledge>=180)+(knowledge>=900)+(knowledge>=3200);
}

// This policy sees only the player's own city and observations.
inline Project choose_project(const Player& v,const City& city,Focus focus) {
    if(city.project!=Project::Idle) return city.project;
    if(focus==Focus::Science) {
        if(!city.lab) return Project::Lab;
        if(v.era>=3) return Project::Launch;
    } else {
        if(!city.theatre) return Project::Theatre;
        if(v.culture>=2500) return Project::Festival;
    }
    if(!city.market) return Project::Market;
    if(!city.lab) return Project::Lab;
    if(!city.theatre) return Project::Theatre;
    return Project::Idle;
}

inline bool wants_peace(const Player& v,int other,int turn) {
    int age=turn-v.war_start[other];
    return v.wars[other] && (age>=24 ||
        (age>=12 && !v.seen_final_project[other] && v.supply<muster_cost));
}

inline void negotiate(Player& a,Player& b,int turn) {
    if(a.eliminated || b.eliminated) {
        a.wars.reset(b.id);
        b.wars.reset(a.id);
        return;
    }
    if(!wants_peace(a,b.id,turn) || !wants_peace(b,a.id,turn)) return;
    a.wars.reset(b.id);
    b.wars.reset(a.id);
    a.truce_until[b.id]=b.truce_until[a.id]=turn+9;
    a.treaties++;
    b.treaties++;
}

inline void produce(Player& v,City& city,int p,Focus focus) {
    v.knowledge+=city.lab?3:0;
    v.culture+=1+4*city.theatre;
    v.gold+=1+2*city.market;
    city.project=choose_project(v,city,focus);
    if(city.project==Project::Idle) return;
    bool final=city.project==Project::Launch || city.project==Project::Festival;
    int cost=final?72:32;
    city.work+=2+(v.memory[p].land==Ridge)+(p==v.home);
    if(final && v.gold>=24 && city.work<cost) {
        v.gold-=24;
        city.work+=v.seen_final_project.any()?6:4;
    }
    if(city.work<cost) return;
    switch(city.project) {
        case Project::Lab: city.lab=true; break;
        case Project::Theatre: city.theatre=true; break;
        case Project::Market: city.market=true; break;
        case Project::Launch: v.launches++; break;
        case Project::Festival: v.festivals++; break;
        case Project::Idle: break;
    }
    city.project=Project::Idle;
    city.work=0;
}

enum class Finish { Running, Science, Culture, Region, Draw, Timeout };
struct Result {
    Finish reason=Finish::Running;
    int winner=-1;
    bool player_finished=false;
    bool operator==(const Result&) const = default;
};

inline Result adjudicate(const Game& game,int limit) {
    Result result;
    for(const auto& v:game.players) {
        if(v.eliminated) continue;
        Finish reason=Finish::Running;
        if(v.launches>=final_projects) reason=Finish::Science;
        else if(v.festivals>=final_projects) reason=Finish::Culture;
        else if(controls_region(v)) reason=Finish::Region;
        if(reason==Finish::Running) continue;
        if(result.winner>=0) return {Finish::Draw,-1,result.player_finished};
        result={reason,v.id,v.id==0};
    }
    if(result.winner<0 && game.round>=limit) return {Finish::Timeout,-1};
    return result;
}

struct Campaign {
    Game game;
    Focus focus;
    bool diplomacy;
    explicit Campaign(uint64_t seed,Focus choice,bool peace,int bonus=30):
        game(seed,true,bonus),focus(choice),diplomacy(peace) {
        game.conflict.industry.resize(cells);
    }

    // The only observable milestone is a visible construction site.
    // Store sightings permanently. Hidden progress and completion stay private.
    void observe_projects(Player& v) const {
        if(v.eliminated) return;
        for(int p:v.discovered) {
            int owner=v.memory[p].owner;
            if(owner<0 || owner==v.id || !v.visible[p]) continue;
            auto project=game.conflict.industry[p].project;
            if(project==Project::Launch || project==Project::Festival)
                v.seen_final_project.set(owner);
        }
    }

    Result step(int limit) {
        auto& players=game.players;
        for(auto& a:players)
            for(int j=a.id+1;j<majors;j++)
                if(diplomacy || a.eliminated || players[j].eliminated)
                    negotiate(a,players[j],game.round+1);
        game.step(Policy::Adaptive);
        for(auto& v:players) {
            if(v.eliminated) continue;
            Focus plan=v.id==0?focus:(v.id%2?Focus::Science:Focus::Culture);
            v.culture+=v.population/2;
            for(int p:v.cities) produce(v,game.conflict.industry[p],p,plan);
            v.era=technology(v.knowledge);
        }
        for(auto& v:players) observe_projects(v);
        return adjudicate(game,limit);
    }
};
} // namespace lab
