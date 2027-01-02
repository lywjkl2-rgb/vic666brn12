#pragma once
#include "tactics.hpp"
#include "strategy.hpp"
#include "navigation.hpp"
#include "resort.hpp"

namespace lab {
// The optional policy sees only its own observation and the supply remaining
// after military recruitment. No world, opponent actions or seed are exposed.
struct CivilianPolicy {
    virtual bool handles(int seat) const { return seat==0; }
    virtual void choose(const Player&, Policy, int, Action&)=0;
    virtual void executed(const Player&, int)=0;
    virtual ~CivilianPolicy()=default;
};

struct TrainingPolicy {
    virtual void decide(const Player&, Strategy&, Intervention, int)=0;
    virtual ~TrainingPolicy()=default;
};

struct Game {
    World world;
    Navigation navigation;
    std::array<Navigation,majors-1> other_navigation{};
    Navigation& navigator(int seat) {
        return seat ? other_navigation[seat-1] : navigation;
    }
    std::array<Player,majors> players{};
    std::array<Patrol,camps> patrols{};
    Conflict conflict;
    CoastMode coast_mode=CoastMode::Legacy;
    bool societies, warfare;
    int rival_bonus;
    std::array<std::optional<Strategy>,majors> strategies{};
    Doctrine doctrine=Doctrine::Baseline;
    int first_upkeep=2;
    Intervention change=Intervention::None;
    int change_until=0;
    Intervention active_change(int seat) const {
        return seat==0 && round<=change_until?change:Intervention::None;
    }
    int round=0;

    explicit Game(uint64_t seed,bool enabled=true,int bonus=30,bool combat=true,int rotation=0):
        world(seed,rotation),societies(enabled),warfare(combat),rival_bonus(bonus) {
        for(int i=0;i<camps;i++) patrols[i].due=1+i%5;
        for(int i=0;i<majors;i++) {
            auto& v=players[i];
            v.id=i;
            v.home=v.scout=world.starts[i];
            v.cities.push_back(v.scout);
            observe(v);
        }
    }

    void enable_borders(int mode) {
        conflict.territory.enable(world,players,mode);
        for(auto& v:players) observe(v);
    }

    void invite(Player& v, Order o) const {
        if(societies && v.order==Unaffiliated) v.invitations|=1<<o;
    }

    void observe(Player& v) const {
        v.visible.reset();
        v.rivals.clear();
        if(v.eliminated) return;
        const auto& territory=conflict.territory;
        auto see=[&](int p) {
            if(territory.active()) v.borders[p].owner=int8_t(territory.owner(world,p));
            v.visible.set(p);
            const Tile& tile=world.tiles[p];
            if(tile.feature!=v.memory[p].feature &&
               (tile.feature==Town || tile.feature==Capital || tile.feature==League))
                for(int q:geometry.sight[p]) v.blocked.set(q);
            v.memory[p]=tile;
            if(v.known[p]) return;
            v.known.set(p);
            v.discovered.push_back(p);
            if(v.memory[p].feature==League) {
                v.contacts++;
                invite(v,Trade);
            }
            if(v.memory[p].feature==Spring) invite(v,Inquiry);
        };
        auto reveal=[&](int center){
            for(int p:geometry.sight[center])
                if(!v.visible[p] && sightline(world,center,p)) see(p);
        };
        reveal(v.scout);
        for(int c:v.cities) reveal(c);
        if(v.settler.pos>=0) reveal(v.settler.pos);
        for(auto& u:v.troops) if(u.hp) reveal(u.pos);
        // An owned plot reveals itself, never an extra ring of neighbours.
        for(int p:v.owned) if(!v.visible[p]) see(p);
        for(const auto& rival:players) if(rival.id!=v.id) {
            for(auto& u:rival.troops)
                if(u.hp && v.visible[u.pos]) v.rivals.push_back({u.pos,rival.id,u.hp});
        }
        v.threats.clear();
        for(const Patrol& r:patrols) {
            if(r.pos>=0 && v.visible[r.pos]) v.threats.push_back(r.pos);
        }
        // Public locations only. No target, route, camp ID or unseen countdown.
        std::sort(v.threats.begin(),v.threats.end());
        v.warnings=int(v.threats.size());
        if(v.warnings && !v.first_warning) v.first_warning=round;
    }

    bool clear_site(int p) const {
        if(!conflict.territory.free(p) || world.tiles[p].land==Sea || world.tiles[p].feature!=Empty) return false;
        for(int q:geometry.sight[p]) {
            Feature f=world.tiles[q].feature;
            if(f==Town || f==Capital || f==League) return false;
        }
        return true;
    }

    void advance_settler(Player& v) {
        auto& trip=v.settler;
        if(trip.pos<0) return;
        if(trip.wait>0) { trip.wait--; return; }
        if(!trip.route.empty()) {
            trip.pos=trip.route.back();
            trip.route.pop_back();
            trip.wait=travel_time(v.memory[trip.pos].land)-1;
            return;
        }
        const int p=trip.pos;
        bool occupied=false;
        for(auto& rival:players) if(rival.id!=v.id)
            for(auto& u:rival.troops) occupied|=u.pos==p;
        if(!occupied && clear_site(p)) {
            world.tiles[p].feature=Town;
            world.tiles[p].owner=v.id;
            v.cities.push_back(p);
            if(conflict.territory.active()) conflict.territory.found(world,v,p);
            if(v.cities.size()==2 && !v.second_city) v.second_city=round;
            v.population++;
        } else {
            v.blocked.set(p);
            v.failed_sites++;
            v.supply+=settlement_cost/2;
        }
        trip={};
    }

    void advance_builder(Player& v,int work,bool resort=false) {
        if(v.builder>=0) {
            if(--v.work_left==0) {
                if(v.building_resort) {
                    if(vacant_beach(v,v.builder)) {
                        v.resorts.set(v.builder);
                        ++v.resort_completions;
                        if(conflict.territory.active())
                            ++conflict.territory.completed[v.id][v.borders[v.builder].ring-1];
                    }
                    v.building_resort=false;
                } else {
                    v.improved.set(v.builder);
                    v.improvements++;
                }
                v.builder=-1;
            }
        } else if(work>=0 && work<cells && v.supply>=builder_cost &&
                  v.known[work] && !v.improved[work] && !v.resorts[work] &&
                  (resort || (v.local(work) && nearest(v.cities,work)==1)) &&
                  v.memory[work].feature==Empty && v.memory[work].land!=Sea) {
            if(resort) {
                if(!builds_resorts(coast_mode) || v.knowledge<resort_science || !vacant_beach(v,work)) return;
                v.building_resort=true;
                ++v.resort_starts;
            }
            v.supply-=builder_cost;
            v.builder=work;
            v.work_left=1+travel_time(v.memory[work].land);
        }
    }

    void execute(Player& v,const Action& a) {
        if(a.join!=Unaffiliated && v.order==Unaffiliated &&
           (v.invitations & (1<<a.join))) {
            v.order=a.join;
            v.joined_turn=round;
            v.invitations=0;
        }
        int site=builds_resorts(coast_mode)?choose_resort(v,a):-1;
        advance_settler(v);
        advance_builder(v,site>=0?site:a.work,site>=0);
        if(a.recruit && v.supply>=guard_cost) {
            v.supply-=guard_cost;
            v.guards++;
        } else if(a.site>=0 && a.site<cells && v.known[a.site] &&
                  v.settler.pos<0 && v.supply>=settlement_cost && v.cities.size()<max_cities) {
            int d=nearest(v.cities,a.site);
            if(d>=4 && d<=7 && v.unclaimed(a.site) && v.memory[a.site].feature==Empty) {
                v.settler=dispatch(v,a.site);
                if(v.settler.pos>=0) v.supply-=settlement_cost;
                else v.blocked.set(a.site);
            }
        }
        if(v.scout_wait>0) v.scout_wait--;
        else if(a.heading>=0 && a.heading<6) {
            int dest=geometry.adjacent[v.scout][a.heading];
            auto& nav=navigator(v.id);
            bool sail=nav.enabled;
            if(dest>=0 && (sail?nav.can_enter(v,dest):world.tiles[dest].land!=Sea)) {
                if(sail) nav.moved(v,dest,round);
                v.scout=dest;
                v.scout_wait=world.tiles[dest].land==Sea?0:travel_time(world.tiles[dest].land)-1;
                v.heading=a.heading;
            }
        }
        for(auto& r:patrols) {
            if(r.pos==v.scout && v.guards>0) {
                r.rest(round+6);
                v.interceptions++;
            }
        }
        auto& t=world.tiles[v.scout];
        if(t.feature==Shrine) {
            t.feature=Empty;
            v.supply+=5;
            invite(v,Ritual);
        } else if(t.feature==Camp && v.guards>0) {
            t.feature=Empty;
            v.cleared++;
            invite(v,Vanguard);
            for(int i=0;i<camps;i++)
                if(world.bases[i]==v.scout) patrols[i].rest(round+1);
        }
    }

    void attack(int target) {
        auto& city=world.tiles[target];
        auto& v=players[city.owner];
        int force=2+(round>=26)+(round>=46);
        int cover=(city.land==Ridge)+(v.order==Vanguard);
        int spent=std::min(force-cover,v.guards);
        v.guards-=spent;
        v.losses+=spent;
        if(!v.raids) v.first_raid=round;
        v.raids++;
        if(spent+cover<force) {
            v.breaches++;
            v.supply=std::max(0,v.supply-10);
            v.food=0;
        }
    }

    void advance_patrols() {
        for(int i=0;i<camps;i++) {
            int base=world.bases[i];
            if(world.tiles[base].feature!=Camp) continue;
            Patrol& r=patrols[i];
            if(r.due>round) continue;
            if(r.phase==Phase::Rest || r.phase==Phase::Search) {
                r.search(world,base,i,round);
            } else if(r.phase==Phase::Return && r.cursor>0) {
                r.pos=r.trail[--r.cursor];
                r.due=round+travel_time(world.tiles[r.pos].land);
            } else if(r.phase==Phase::Return) {
                r.phase=Phase::Muster;
                r.due=round+2;
            } else if(r.cursor<r.length) {
                r.phase=Phase::Assault;
                r.pos=r.trail[++r.cursor];
                r.due=round+travel_time(world.tiles[r.pos].land);
            } else {
                attack(r.target);
                r.rest(round+6);
            }
        }
    }

    void grow(Player& v,FieldLog* log=nullptr) const {
        int n=int(v.cities.size()), fields=0, hills=0;
        for(int c:v.cities) {
            fields+=world.tiles[c].land==Plain;
            hills+=world.tiles[c].land==Ridge;
        }
        v.food+=n+fields+v.improvements+(v.order==Ritual?2:0);
        if(v.food>=10+v.population) {
            v.food-=10+v.population;
            v.population++;
        }
        int income=2+n+hills+v.improvements+v.population/3+std::min(2,v.contacts)
                    +(v.order==Trade?2:0);
        if(v.id!=0) {
            v.bonus_credit+=income*rival_bonus;
            income+=v.bonus_credit/100;
            v.bonus_credit%=100;
        }
        // Deployed units consume income before it can fund replacements.
        int upkeep=0;
        for(auto& u:v.troops) if(u.hp) upkeep+=(v.id==0?first_upkeep:2);
        if(log && v.id==0) log->paid+=std::min(upkeep,v.supply+income);
        v.supply=std::max(0,v.supply+income-upkeep);
        v.knowledge+=v.population+(v.order==Inquiry?2*n:0);
    }

    void step(Policy style,bool explore=false,bool capitals=false,FieldLog* log=nullptr,
              CivilianPolicy* civilian=nullptr, TrainingPolicy* training=nullptr) {
        round++;
        std::array<Action,majors> actions;
        std::array<Orders,majors> orders;
        // Classify successful recruitment by the state when the order was made,
        // before this turn's declarations can change it.
        const bool peaceful=players[0].wars.none();
        if(training && warfare && strategies[0])
            training->decide(players[0],*strategies[0],active_change(0),round);
        // All players submit from the previous end-of-round observation.
        for(auto& v:players) {
            if(v.eliminated) continue;
            Policy role=v.id==0?style:Policy(v.id%3);
            const auto& strategy=strategies[v.id];
            Intervention active=active_change(v.id);
            actions[v.id]=decide(v,strategy?strategy->opening:role,active);
            if((active==Intervention::Scout || explore || (v.id==0 && advanced_scout(doctrine))) && !v.scout_wait) {
                int d=explore_frontier(v);
                if(d>=0) actions[v.id].heading=d;
            }
            if(auto& nav=navigator(v.id); nav.enabled)
                actions[v.id].heading=nav.direction(v,actions[v.id].heading);
            if(warfare) {
                if(strategy) orders[v.id]=strategy->orders(v,active);
                else if(v.id==0 && doctrine!=Doctrine::Baseline)
                    orders[v.id]=field_orders(v,role,doctrine);
                else orders[v.id]=plan_war(v,role,capitals);
                if(log && log->declaration && v.id==0 && strategy)
                    log->declaration->observe(v,*strategy,active,orders[0],round);
                if(log && v.id==0) log_orders(*log,v,orders[v.id],round);
            }
        }
        const auto wars_before=players[0].wars;
        for(auto& v:players) {
            auto& o=orders[v.id];
            if(o.declare_on<0) continue;
            Conflict::declare(v,players[o.declare_on],round);
            if(log && v.id==0 && !log->first_declaration && v.wars[o.declare_on])
                log->first_declaration=round;
        }
        if(log && log->declaration && players[0].first_war==round)
            log->declaration->opening_army=DeclarationLog::army(players[0]);
        if(log && log->outbreak)
            log->outbreak->record(round,wars_before,players[0].wars,orders);
        for(int j=0;j<majors;j++) {
            int i=(round+j)%majors;
            if(players[i].eliminated) continue;
            bool trained=false;
            if(orders[i].muster_at>=0) {
                int before=players[i].supply;
                Conflict::muster(players[i],orders[i].muster_at);
                if(log && i==0 && before>players[i].supply) {
                    trained=true;
                    log->record_muster(round,peaceful,int(players[i].cities.size()));
                    if(actions[i].site>=0 && before>=settlement_cost &&
                       players[i].supply<settlement_cost) log->displaced++;
                }
            }
            bool consult=civilian && civilian->handles(i);
            if(consult) {
                Policy role=strategies[i]?strategies[i]->opening:(i==0?style:Policy(i%3));
                civilian->choose(players[i],role,round,actions[i]);
            }
            const int supply_before=players[i].supply;
            execute(players[i],actions[i]);
            if(consult) civilian->executed(players[i],round);
            if(trained && !log->combined_turn && actions[i].work>=0 && actions[i].site>=0 &&
               supply_before-players[i].supply==builder_cost+settlement_cost) {
                log->combined_turn=round;
                log->combined_supply=supply_before;
            }
        }
        if(warfare) for(int j=0;j<majors;j++) {
            auto& a=players[(j+round)%majors];
            for(int k=0;k<max_squads;k++) {
                auto& u=a.troops[k];
                auto move=orders[a.id].moves[k];
                bool walking=log && a.id==0 && u.hp && !u.wait &&
                             move.destination>=0 && move.attack_owner<0;
                conflict.resolve(world,players,a,u,move,round,log);
                if(walking) {
                    log->attempts++;
                    log->blocked+=u.pos!=move.destination;
                }
            }
        }
        advance_patrols();
        conflict.territory.expand(world,players,round,[&](int c) {
            return conflict.industry.empty()?1:local_culture(conflict.industry[c]);
        });
        for(auto& v:players) {
            if(!v.eliminated) grow(v,log);
            if(log && v.id==0 && !log->first_four && v.cities.size()>=4) log->first_four=round;
            if(log && v.id==0 && round==50) {
                log->towns50=int(v.cities.size());
                log->pop50=v.population;
            }
            v.round=round;
            observe(v);
            if(auto& nav=navigator(v.id); nav.enabled) nav.observed(v,round);
        }
    }
};
} // namespace lab
