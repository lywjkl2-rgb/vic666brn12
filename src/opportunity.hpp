#pragma once
#include "expansion.hpp"
#include <ostream>

namespace lab {
constexpr const char* opportunity_extra[]={"turn","route_time","build_time","priority"};
using OpportunityView=std::array<int,std::size(expansion_names)+std::size(opportunity_extra)>;

// Only the first affordable joint opportunity is a learned decision.
struct FirstChoice {
    ChoicePolicy policy{};
    OpportunityView view{};
    int action=-1;
};

struct OpportunityRun final : CivilianPolicy {
    static constexpr int start=16, last=120;
    int end=60;
    bool intervene=false;
    std::array<ChoicePolicy,2> rules{};
    std::array<OpportunityView,2> states{};
    std::array<int,2> dispatches{-1,-1};
    int shortfall=0, no_route=0, events=0, rich=0, late=0, departures=0;
    int deferred=0, next_turn=0, changed=0;
    int pending=0, expected=-1;
    bool allow_joint=false;
    int completed=0;
    FirstChoice* first=nullptr;

    void choose(const Player& v, Policy style, int turn, Action& order) override {
        expected=-1;
        if(turn<start || turn>last || v.settler.pos>=0 || v.builder>=0 ||
           v.cities.size()>=max_cities || v.improvements>=int(v.cities.size()) ||
           v.supply<builder_cost) return;
        const bool priority=turn<=end;
        const Action build=priority?decide(v,style):order;
        if(build.work<0) return;
        if(v.supply<settlement_cost) { ++shortfall; return; }
        const Action settle=priority?order:decide(v,style,Intervention::Settle);
        auto route=dispatch(v,settle.site);
        if(route.pos<0) { ++no_route; return; }

        bool send=priority;
        const bool enough=v.supply>=settlement_cost+builder_cost;
        const bool deciding=first && enough && rich==0;
        if(events<2 || deciding) {
            OpportunityView x{};
            auto baseline=expansion_view(v);
            std::copy(baseline.begin(),baseline.end(),x.begin());
            int travel=0;
            for(int p:route.route) travel+=travel_time(v.memory[p].land);
            size_t i=baseline.size();
            x[i++]=turn;
            x[i++]=travel;
            x[i++]=1+travel_time(v.memory[build.work].land);
            x[i]=priority;
            if(events<2) {
                states[events]=x;
                if(intervene) send=rules[events].alternate(x);
                dispatches[events]=send;
            }
            if(deciding) {
                first->view=x;
                first->action=allow_joint && first->policy.alternate(x);
            }
        }
        ++events;
        late+=turn>60;
        changed+=send!=priority;
        rich+=enough;
        if(allow_joint && enough && (!deciding || first->action)) {
            order.work=build.work;
            order.site=settle.site;
            expected=2;
            return;
        }
        if(!send && enough) { ++deferred; pending=turn+1; }
        departures+=send;
        expected=send;
        order.work=send?-1:build.work;
        order.site=send?settle.site:-1;
    }

    void executed(const Player& v,int turn) override {
        if(expected>=0) {
            bool sent=v.settler.pos>=0, started=v.builder>=0;
            if(sent!=(expected!=0) || started!=(expected!=1))
                throw std::logic_error("Civilian action was not executed");
            completed+=sent && started;
        }
        if(pending==turn) {
            next_turn+=v.settler.pos>=0;
            pending=0;
        }
    }

    static void header(std::ostream& out) {
        out<<",shortfall,no_route,events,rich,late,departures,deferred,next_turn,changed";
        for(int j=0;j<2;++j) {
            out<<",send"<<j;
            for(auto name:expansion_names) out<<",e"<<j<<'_'<<name;
            for(auto name:opportunity_extra) out<<",e"<<j<<'_'<<name;
        }
    }

    void write(std::ostream& out) const {
        for(int value:{shortfall,no_route,events,rich,late,departures,deferred,next_turn,changed})
            out<<','<<value;
        for(int j=0;j<2;++j) {
            out<<','<<dispatches[j];
            for(int value:states[j]) out<<','<<value;
        }
    }
};
} // namespace lab
