#pragma once
#include "simulation.hpp"
#include <ostream>

namespace lab {
// Era counts and base costs from the public data snapshot linked in Step 30.
// The speed conversion and simultaneous award order are research assumptions.
struct WriterRace {
    static constexpr std::array<int,7> candidates{4,3,5,5,5,2,1};
    static constexpr std::array<int,7> base{60,120,240,420,660,960,1320};
    std::array<int,majors> points{}, hired{}, waiting{};
    using Pool=std::array<int,7>;
    Pool pool=candidates;
    int awarded=0, first=0, second=0;

    static int cost(int index,const Pool& counts=candidates) {
        for(size_t i=0;i<base.size();++i) {
            if(index<counts[i]) return base[i]/2;
            index-=counts[i];
        }
        return 0;
    }
    void advance(Game& g) {
        int price=cost(awarded,pool), best=-1;
        for(int k=0;k<majors;++k) {
            int i=(g.round-1+k)%majors;
            const auto& v=g.players[i];
            if(v.eliminated || !price) continue;
            for(int p:v.cities) {
                const auto& c=g.conflict.industry[p];
                points[i]+=2*int(c.theatre)+int(c.museum);
            }
            if(points[i]>=price && (best<0 || points[i]>points[best])) best=i;
        }
        if(best>=0) {
            points[best]-=price;
            ++awarded;
            ++hired[best];
            waiting[best]+=2;
            if(!best && !first) first=g.round;
            else if(!best && !second) second=g.round;
        }
        for(const auto& v:g.players) if(!v.eliminated && waiting[v.id]) {
            for(int p:v.cities) {
                auto& c=g.conflict.industry[p];
                if(!c.theatre) continue;
                int n=std::min(2-c.books,waiting[v.id]);
                c.books+=n;
                waiting[v.id]-=n;
                if(!waiting[v.id]) break;
            }
        }
    }
    static void header(std::ostream& out) {
        out<<",writer_first,writer_awards,writer_hired,writer_waiting,writer_points,book_slots,books,all_books,all_waiting";
    }
    void write(std::ostream& out,const Game& g,bool active) const {
        int slots=0,books=0,total=0,pending=0;
        for(const auto& v:g.players) {
            pending+=waiting[v.id];
            for(int p:v.cities) {
                const auto& c=g.conflict.industry[p];
                int n=active?c.books:c.writing_age/16;
                total+=n;
                if(!v.id) {
                    slots+=2*int(c.theatre);
                    books+=n;
                }
            }
        }
        for(int x:{first,awarded,hired[0],waiting[0],points[0],slots,books,total,pending}) out<<','<<x;
    }
};
} // namespace lab
