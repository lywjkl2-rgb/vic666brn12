#pragma once
#include "campaign.hpp"
#include <string>

namespace lab {
constexpr int choice_turn=70;
constexpr const char* feature_names[]={
    "towns","population","supply","wars","rivals","warnings","explored","contacts",
    "knowledge","culture","labs","theatres","science_eta","culture_eta","eta_gap"
};
using Features=std::array<int,std::size(feature_names)>;

// Only currently owned city buildings are observable to the decision maker.
inline Features observe_choice(const Player& v,int labs,int theatres,int culture_required) {
    int n=int(v.cities.size());
    auto eta=[](int remaining,int rate) {
        return (std::max(0,remaining)+rate-1)/rate;
    };
    int science=eta(3200-v.knowledge,std::max(1,v.population+3*labs+(v.order==Inquiry?2*n:0)));
    int culture=eta(culture_required-v.culture,std::max(1,v.population/2+n+4*theatres));
    return {n,v.population,v.supply,int(v.wars.count()),int(v.rivals.size()),v.warnings,
            int(v.discovered.size()),v.contacts,v.knowledge,v.culture,labs,theatres,
            science,culture,culture-science};
}

struct Split {
    int feature=0, cut=0;
    bool above=false;
    bool science(const Features& x) const { return (x[feature]>cut)==above; }
};

struct ChoicePolicy {
    std::array<Split,3> voters{};
    bool science(const Features& x) const {
        int votes=0;
        for(auto& voter:voters) votes+=voter.science(x);
        return votes>=2;
    }
};

struct Decision {
    Features x{};
    int action=-1;
    void apply(Campaign& match,const ChoicePolicy& policy) {
        const auto& v=match.game.players[0];
        if(match.game.round!=choice_turn || v.eliminated || action!=-1) return;
        int labs=0,theatres=0;
        for(int p:v.cities) {
            const auto& city=match.game.conflict.industry[p];
            labs+=city.lab;
            theatres+=city.theatre;
        }
        x=observe_choice(v,labs,theatres,match.rules.culture_required());
        action=policy.science(x);
        match.commitments[0]=action?Focus::Science:Focus::Culture;
    }
};
} // namespace lab
