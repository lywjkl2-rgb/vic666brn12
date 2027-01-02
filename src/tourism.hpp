#pragma once
#include "trade.hpp"
#include "writers.hpp"
#include <ostream>

namespace lab {
// Independent research model. These scales have not been calibrated to a game build.
enum class TourismMode { Legacy, Normal, MuteHome };
constexpr int culture_per_resident=50, tourism_per_visitor=100*majors;

struct Attractions {
    int writing=0, artifacts=0, coast=0;
    int total() const { return writing+artifacts+coast; }
    bool operator==(const Attractions&) const = default;
};

// The city keeps its collection on capture. Only our own city, facilities
// and observed terrain are needed to update an attraction.
inline void collect(City& c, int knowledge, Attractions& a,bool compete=false) {
    if(!compete && c.theatre && c.writing_age<32) ++c.writing_age;
    if(c.museum && knowledge>=900 && c.dig_age<36) ++c.dig_age;
    a.writing+=(compete?c.books:c.writing_age/16)*(knowledge>=900?4:2);
    a.artifacts+=(c.dig_age/12)*3;
}

inline int coastal_tourism(const Player& v) {
    if(v.knowledge<3200) return 0;
    int sum=0;
    for(int p:v.discovered) {
        if(!v.improved[p] || v.memory[p].land!=Plain || v.memory[p].feature!=Empty) continue;
        for(int q:geometry.adjacent[p]) {
            if(q>=0 && v.known[q] && v.memory[q].land==Sea) {
                sum+=4;
                break;
            }
        }
    }
    return sum;
}

// Engine-only counters. Row i accumulates tourism from destination i
// toward each origin j. Neither this matrix nor its totals go to a policy.
struct Tourism {
    // Sensitivity switches only. Legacy experiments retain both online assumptions.
    bool unscaled_home=false, unscaled_away=false;
    using Counts=std::array<int,majors>;
    std::array<Counts,majors> pressure{};
    std::array<std::bitset<majors>,majors> met{};
    std::array<Attractions,majors> sources{};
    TradeRoute trade;
    bool all_trade=false;
    std::array<TradeRoute,majors-1> other_trade{};
    TradeRoute& merchant(int seat) {
        return seat ? other_trade[seat-1] : trade;
    }
    WriterRace writers;
    Counts domestic{}, foreign{}, target{};
    std::bitset<majors> alive;
    std::array<int,8> hundred{};

    void discover(const Player& v) {
        auto meet=[&](int j) {
            if(j>=0 && j<majors && j!=v.id) {
                met[v.id].set(j);
                met[j].set(v.id);
            }
        };
        for(auto u:v.rivals) meet(u.owner);
        for(int j=0;j<majors;++j) if(v.wars[j]) meet(j);
        if(met[v.id].count()==majors-1) return;
        for(int p:v.discovered)
            if(v.visible[p]) meet(v.memory[p].owner);
    }

    void resolve(const Counts& culture, TourismMode mode, bool expand_home=false) {
        domestic.fill(0);
        foreign.fill(0);
        target.fill(0);
        for(int i=0;i<majors;++i) if(alive[i])
            domestic[i]=culture[i]/(unscaled_home?100:culture_per_resident);
        for(int i=0;i<majors;++i) if(alive[i]) {
            int output=(i==0 && mode==TourismMode::MuteHome)?0:sources[i].total();
            for(int j=0;j<majors;++j) if(i!=j && alive[j]) {
                // The extra route exists solely for scoring. Never write met[].
                if(!met[i][j] && !(expand_home && (i==0 || j==0))) continue;
                pressure[i][j]+=output;
                int visitors=pressure[i][j]/(unscaled_away?200*majors:tourism_per_visitor);
                foreign[i]+=visitors;
                domestic[j]=std::max(0,domestic[j]-visitors);
            }
        }
        // Compute thresholds only after every civilization's traffic settles.
        for(int i=0;i<majors;++i) if(alive[i])
            for(int j=0;j<majors;++j) if(i!=j && alive[j])
                target[i]=std::max(target[i],domestic[j]+1);
    }

    bool won(int i) const { return alive[i] && target[i]>0 && foreign[i]>=target[i]; }

    void advance(Game& g,TourismMode mode,int reach_from=0,TradeMode commerce=TradeMode::Off,bool compete=false) {
        if(compete) writers.advance(g);
        Counts culture{};
        alive.reset();
        sources.fill({});
        for(const auto& v:g.players) if(!v.eliminated) {
            int i=v.id;
            alive.set(i);
            culture[i]=v.culture;
            discover(v);
            auto& a=sources[i];
            for(int p:v.cities) collect(g.conflict.industry[p],v.knowledge,a,compete);
            a.coast=coastal_tourism(v);
        }
        if(commerce!=TradeMode::Off && mode==TourismMode::Normal)
            for(int i=0;i<(all_trade?majors:1);++i)
                merchant(i).advance(g,commerce,sources[i].total(),pressure[i],i);
        resolve(culture,mode,reach_from>0 && g.round>=reach_from);
        if(g.round==100 && alive[0])
            hundred={culture[0],sources[0].writing,sources[0].artifacts,sources[0].coast,
                     int((met[0]&alive).count()),domestic[0],foreign[0],target[0]};
    }

    static void header(std::ostream& out) {
        out<<",culture100,writing100,artifacts100,coast100,met100,domestic100,foreign100,target100";
        for(int i=0;i<majors;++i) {
            for(auto field:{"alive","earned","domestic","foreign","target","met","legacy_projects"})
                out<<','<<field<<i;
            for(int j=0;j<majors;++j) out<<",pressure"<<i<<'_'<<j;
        }
    }
    void write(std::ostream& out,const Game& g) const {
        for(int n:hundred) out<<','<<n;
        for(int i=0;i<majors;++i) {
            out<<','<<alive[i]<<','<<g.players[i].culture<<','<<domestic[i]<<','<<foreign[i]
               <<','<<target[i]<<','<<met[i].to_ulong()<<','<<g.players[i].festivals;
            for(int n:pressure[i]) out<<','<<n;
        }
    }
};
} // namespace lab
