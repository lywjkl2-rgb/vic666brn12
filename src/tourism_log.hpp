#pragma once
#include "tourism.hpp"

namespace lab {
// Post-resolution audit only. No access from the game or the player policy.
struct TourismLog {
    using Totals=std::array<int,3>;
    Totals first{}, produced{};
    int first_visitor=0;
    struct Link {
        int contact=0;
        Totals before{}, sent{};
    };
    std::array<Link,majors> links{};

    void sample(const Tourism& t,int turn) {
        if(!t.alive[0]) return;
        if(!first_visitor && t.foreign[0]) first_visitor=turn;
        const auto& s=t.sources[0];
        Totals amount{s.writing,s.artifacts,s.coast};
        for(int k=0;k<3;++k) {
            if(amount[k] && !first[k]) first[k]=turn;
            produced[k]+=amount[k];
        }
        for(int j=1;j<majors;++j) if(t.alive[j]) {
            auto& link=links[j];
            if(!link.contact && t.met[0][j]) link.contact=turn;
            auto& dest=link.contact?link.sent:link.before;
            for(int k=0;k<3;++k) dest[k]+=amount[k];
        }
    }

    static void header(std::ostream& out) {
        out<<",first_visitor";
        for(auto type:{"first","produced"})
            for(auto source:{"writing","artifacts","coast"}) out<<','<<type<<'_'<<source;
        for(int j=1;j<majors;++j) {
            out<<",contact_turn"<<j;
            for(auto type:{"before","sent"})
                for(auto source:{"writing","artifacts","coast"}) out<<','<<type<<'_'<<source<<j;
        }
    }
    void write(std::ostream& out) const {
        out<<','<<first_visitor;
        for(int n:first) out<<','<<n;
        for(int n:produced) out<<','<<n;
        for(int j=1;j<majors;++j) {
            out<<','<<links[j].contact;
            for(int n:links[j].before) out<<','<<n;
            for(int n:links[j].sent) out<<','<<n;
        }
    }
};
} // namespace lab
