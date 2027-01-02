#pragma once
#include "tourism.hpp"

namespace lab {
enum class Focus { Science, Culture };
constexpr int final_projects=8;
struct Rules {
    Doctrine doctrine=Doctrine::Baseline;
    int first_upkeep=2;
    int project_cost=72, unlock_pct=100, rotation=0;
    bool respond=true, explore=false, capitals=false, region_only=false;
    int culture_pct=100;
    TourismMode tourism=TourismMode::Legacy;
    int reach_from=0; // 0 keeps observed contacts only
    TradeMode commerce=TradeMode::Off;
    bool compete=false;
    int culture_required() const { return 25*unlock_pct*culture_pct/100; }
};
inline int technology(int knowledge) {
    return (knowledge>=180)+(knowledge>=900)+(knowledge>=3200);
}

// This policy sees only the player's own city and observations.
inline Project choose_project(const Player& v,const City& city,Focus focus,const Rules& rules={},bool allow_final=true) {
    if(city.project!=Project::Idle) return city.project;
    if(focus==Focus::Science) {
        if(!city.lab) return Project::Lab;
        if(allow_final && v.era>=3 && (rules.unlock_pct==100 || v.knowledge>=32*rules.unlock_pct)) return Project::Launch;
    } else {
        if(!city.theatre) return Project::Theatre;
        if(rules.tourism!=TourismMode::Legacy) {
            if(!city.museum) return Project::Museum;
        } else if(allow_final && v.culture>=rules.culture_required()) return Project::Festival;
    }
    if(!city.market) return Project::Market;
    if(!city.lab) return Project::Lab;
    if(!city.theatre) return Project::Theatre;
    return Project::Idle;
}

inline bool wants_peace(const Player& v,int other,int turn) {
    int age=turn-v.war_start[other];
    return v.wars[other] && (age>=24 ||
        (age>=12 && !v.alerted(other) && v.supply<muster_cost));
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

inline void produce(Player& v,City& city,int p,Focus focus,const Rules& rules={},bool allow_final=true) {
    v.knowledge+=city.lab?3:0;
    v.culture+=local_culture(city);
    v.gold+=1+2*city.market;
    city.project=choose_project(v,city,focus,rules,allow_final);
    if(city.project==Project::Idle) return;
    bool final=city.project==Project::Launch || city.project==Project::Festival;
    int cost=final?rules.project_cost:32;
    city.work+=2+(v.memory[p].land==Ridge)+(p==v.home);
    if(final && v.gold>=24 && city.work<cost) {
        v.gold-=24;
        city.work+=(v.respond && v.seen_final_project.any())?6:4;
    }
    if(city.work<cost) return;
    switch(city.project) {
        case Project::Lab: city.lab=true; break;
        case Project::Theatre: city.theatre=true; break;
        case Project::Museum: city.museum=true; break;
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

inline Result adjudicate(const Game& game,int limit,bool region_only=false,const Tourism* visitors=nullptr) {
    Result result;
    for(const auto& v:game.players) {
        if(v.eliminated) continue;
        Finish reason=Finish::Running;
        if(!region_only && v.launches>=final_projects) reason=Finish::Science;
        else if(!region_only && (visitors?visitors->won(v.id):v.festivals>=final_projects)) reason=Finish::Culture;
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
    std::array<std::optional<Focus>,majors> commitments{};
    Focus focus;
    bool diplomacy;
    Rules rules;
    Tourism tourism;
    explicit Campaign(uint64_t seed,Focus choice,bool peace,int bonus=30,Rules options={}):
        game(seed,true,bonus,true,options.rotation),focus(choice),diplomacy(peace),rules(options) {
        for(auto& v:game.players) v.respond=rules.respond;
        game.doctrine=rules.doctrine;
        game.first_upkeep=rules.first_upkeep;
        if(garrison(game.doctrine)) game.players[0].occupied_until.resize(cells);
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

    Result step(int limit,FieldLog* log=nullptr,CivilianPolicy* civilian=nullptr,
                TrainingPolicy* training=nullptr) {
        auto& players=game.players;
        for(auto& a:players)
            for(int j=a.id+1;j<majors;j++)
                if(diplomacy || a.eliminated || players[j].eliminated)
                    negotiate(a,players[j],game.round+1);
        game.step(Policy::Adaptive,rules.explore,rules.capitals,log,civilian,training);
        for(auto& v:players) {
            if(v.eliminated) continue;
            Focus plan=v.id==0?focus:(v.id%2?Focus::Science:Focus::Culture);
            v.culture+=v.population/2;
            if(game.strategies[v.id]) {
                const auto& s=*game.strategies[v.id];
                auto& committed=commitments[v.id];
                // Mixed economies finish along the first unlocked path. Decide
                // once per turn before resolving any city's production.
                if(!committed) {
                    bool science=v.era>=3 && v.knowledge>=32*rules.unlock_pct;
                    bool culture=rules.tourism==TourismMode::Legacy && v.culture>=rules.culture_required();
                    if(s.science_pct==100 || (s.science_pct>0 && science &&
                       (!culture || s.science_pct>=50))) committed=Focus::Science;
                    else if(s.science_pct==0 || culture) committed=Focus::Culture;
                }
                int index=0;
                for(int p:v.cities) {
                    Focus local=s.science_city(index++)?Focus::Science:Focus::Culture;
                    produce(v,game.conflict.industry[p],p,committed.value_or(local),rules,committed.has_value());
                }
            } else {
                for(int p:v.cities) produce(v,game.conflict.industry[p],p,plan,rules);
            }
            v.era=technology(v.knowledge);
        }
        for(auto& v:players) observe_projects(v);
        if(rules.tourism!=TourismMode::Legacy) {
            tourism.advance(game,rules.tourism,rules.reach_from,rules.commerce,rules.compete);
            return adjudicate(game,limit,rules.region_only,&tourism);
        }
        return adjudicate(game,limit,rules.region_only);
    }
};
} // namespace lab
