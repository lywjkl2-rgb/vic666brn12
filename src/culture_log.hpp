#pragma once
#include "campaign.hpp"
#include <ostream>

namespace lab {
// End-of-turn audit of our own economy only. No reference is passed to a policy.
struct CultureLog {
    static constexpr std::array turns{25,50,75,100,120};
    struct Snapshot {
        int cities=0, population=0, culture=0, base=0, people=0;
    };
    std::array<Snapshot,turns.size()> history{};
    int goal=0, start=0, first=0, fourth=0, seventh=0, eighth=0;
    int active=0, base=0, people=0;

    void sample(const Campaign& match) {
        const auto& game=match.game;
        const auto& v=game.players[0];
        const int t=game.round;
        active=0;
        if(v.eliminated) return;
        for(int p:v.cities)
            active+=game.conflict.industry[p].project==Project::Festival;
        if(!goal && v.culture>=match.rules.culture_required()) goal=t;
        if(!start && (active || v.festivals)) start=t;
        if(!first && v.festivals>=1) first=t;
        if(!fourth && v.festivals>=4) fourth=t;
        if(!seventh && v.festivals>=7) seventh=t;
        if(!eighth && v.festivals>=final_projects) eighth=t;
        // Production happens after city transfers and growth. The remainder
        // of cumulative culture is from already completed theatres.
        base+=int(v.cities.size());
        people+=v.population/2;
        for(size_t i=0;i<turns.size();++i)
            if(t==turns[i])
                history[i]={int(v.cities.size()),v.population,v.culture,base,people};
    }

    static void header(std::ostream& out) {
        out<<",culture_goal,festival_start,festival_first,festival_fourth,festival_seventh,festival_eighth,festival_active";
        for(int t:turns)
            for(auto field:{"cities","population","culture","base","people"})
                out<<",track_"<<field<<t;
    }
    void write(std::ostream& out) const {
        for(int n:{goal,start,first,fourth,seventh,eighth,active}) out<<','<<n;
        for(const auto& h:history)
            for(int n:{h.cities,h.population,h.culture,h.base,h.people}) out<<','<<n;
    }
};
} // namespace lab
