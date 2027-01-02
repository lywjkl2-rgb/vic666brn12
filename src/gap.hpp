#pragma once
#include "tourism.hpp"

namespace lab {
// Observer owned by the runner. Only reads settled turns, never feeds a policy.
struct GapLog {
    std::array<Attractions,majors> total{};
    Tourism::Counts onset{}, arrival{};

    void sample(const Tourism& t, int turn) {
        for(int i=0;i<majors;++i) if(t.alive[i]) {
            const auto& a=t.sources[i];
            if(!onset[i] && a.total()) onset[i]=turn;
            if(!arrival[i] && t.foreign[i]) arrival[i]=turn;
            total[i].writing+=a.writing;
            total[i].artifacts+=a.artifacts;
            total[i].coast+=a.coast;
        }
    }

    static void header(std::ostream& out) {
        for(int i=0;i<majors;++i) {
            for(auto key:{"alive","domestic","foreign","target","onset","arrival","writing","artifacts","coast","met"})
                out<<','<<key<<i;
            for(int j=0;j<majors;++j) out<<",sent"<<i<<'_'<<j<<",bonus"<<i<<'_'<<j;
        }
    }

    void write(std::ostream& out,const Tourism& t) const {
        for(int i=0;i<majors;++i) {
            const auto& a=total[i];
            const auto& route=i?t.other_trade[i-1]:t.trade;
            out<<','<<t.alive[i]<<','<<t.domestic[i]<<','<<t.foreign[i]<<','<<t.target[i]
               <<','<<onset[i]<<','<<arrival[i]<<','<<a.writing<<','<<a.artifacts<<','<<a.coast
               <<','<<t.met[i].to_ulong();
            for(int j=0;j<majors;++j) out<<','<<t.pressure[i][j]<<','<<route.extra[j];
        }
    }
};
}
