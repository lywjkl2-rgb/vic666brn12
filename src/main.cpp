#include "study.hpp"
#include <memory>
#include <atomic>
#include <charconv>
#include <chrono>
#include <exception>
#include <iostream>
#include <mutex>
#include <sstream>
#include <string_view>
#include <thread>

using namespace lab;

static int number(std::string_view s, int lo,int hi) {
    int x=0;
    auto [end,ec]=std::from_chars(s.begin(),s.end(),x);
    if(ec!=std::errc{} || end!=s.end() || x<lo || x>hi)
        throw std::invalid_argument("invalid parameter: "+std::string(s));
    return x;
}

static void metrics(std::ostream& out, int seed, const Game& game) {
    const auto& v=game.players[0];
    out<<seed<<','<<v.round<<','<<v.cities.size()<<','<<v.second_city<<','
       <<v.population<<','<<v.supply<<','<<v.knowledge<<','<<v.guards<<','
       <<v.discovered.size()<<','<<v.contacts<<','<<v.warnings<<','<<v.raids<<','
       <<v.losses<<','<<v.breaches<<','<<v.cleared<<','
       <<v.improvements<<','<<v.interceptions<<','<<v.failed_sites<<','
       <<v.first_warning<<','<<v.first_raid<<','<<v.joined_turn<<','
       <<v.first_war<<','<<v.battles<<','<<v.fallen<<','<<v.taken<<','<<v.ceded<<','
       <<v.eliminated<<','<<int(!v.eliminated)<<','<<int(std::find(v.cities.begin(),v.cities.end(),v.home)!=v.cities.end())
       <<','<<int(controls_region(v))<<','<<v.order;
}

static void snapshot(std::ostream& out, int seed, const Game& game) {
    const auto& v=game.players[0];
    out<<"{\"metrics\":[";
    metrics(out,seed,game);
    out<<"],\"settler\":"<<v.settler.pos<<",\"builder\":"<<v.builder<<",\"threats\":[";
    for(size_t i=0;i<v.threats.size();i++) out<<(i?",":"")<<v.threats[i];
    out<<"],\"scout\":"<<v.scout<<",\"city_tiles\":[";
    for(size_t i=0;i<v.cities.size();i++) out<<(i?",":"")<<v.cities[i];
    out<<"],\"soldiers\":[";
    bool comma=false;
    auto write=[&](int pos,int owner,int hp) {
        out<<(comma?",":"")<<'['<<pos<<','<<owner<<','<<hp<<']';
        comma=true;
    };
    for(auto u:v.troops) if(u.hp) write(u.pos,v.id,u.hp);
    for(auto r:v.rivals) write(r.pos,r.owner,r.hp);
    out<<"],\"tiles\":[";
    for(size_t i=0;i<v.discovered.size();i++) {
        int p=v.discovered[i];
        auto t=v.memory[p];
        out<<(i?",":"")<<'['<<p<<','<<t.land<<','<<t.feature<<','<<t.owner
           <<','<<v.visible[p]<<']';
    }
    out<<"]}\n";
}

int main(int argc,char** argv) try {
    bool study=argc>1 && std::string_view(argv[1])=="study";
    bool field=argc>1 && std::string_view(argv[1])=="field";
    bool campaign=field || study || (argc>1 && std::string_view(argv[1])=="campaign");
    if(campaign) { argc--; argv++; }
    Rules rules;
    if(field) {
        if(argc!=10) throw std::invalid_argument(
            "usage: frontier field FIRST_SEED GAMES ROUNDS THREADS FOCUS TRUCES RIVAL_BONUS DOCTRINE UPKEEP");
        rules.doctrine=Doctrine(number(argv[8],0,6));
        rules.first_upkeep=number(argv[9],0,20);
    } else if(study) {
        if(argc!=15) throw std::invalid_argument(
            "usage: frontier study FIRST_SEED GAMES ROUNDS THREADS FOCUS TRUCES RIVAL_BONUS "
            "PROJECT_COST UNLOCK_PCT ROTATION RESPOND EXPLORE CAPITALS REGION_ONLY");
        rules.project_cost=number(argv[8],1,1000);
        rules.unlock_pct=number(argv[9],100,300);
        rules.rotation=number(argv[10],0,majors-1);
        rules.respond=number(argv[11],0,1);
        rules.explore=number(argv[12],0,1);
        rules.capitals=number(argv[13],0,1);
        rules.region_only=number(argv[14],0,1);
    } else if(campaign && argc!=8) throw std::invalid_argument(
        "usage: frontier campaign FIRST_SEED GAMES ROUNDS THREADS FOCUS TRUCES RIVAL_BONUS");
    if(!campaign && argc!=9 && argc!=10) throw std::invalid_argument(
        "usage: frontier FIRST_SEED GAMES ROUNDS THREADS SOCIETIES POLICY TRACE RIVAL_BONUS [WAR]");
    int seed=number(argv[1],0,2000000000), count=number(argv[2],1,1000000);
    int rounds=number(argv[3],1,250), threads=number(argv[4],1,64);
    bool societies=campaign || number(argv[5],0,1);
    Policy policy=campaign?Policy::Adaptive:Policy(number(argv[6],0,2));
    bool trace=!campaign && number(argv[7],0,1);
    int bonus=number(argv[campaign?7:8],0,100);
    bool combat=campaign || argc==9 || number(argv[9],0,1);
    Focus focus=campaign?Focus(number(argv[5],0,1)):Focus::Science;
    bool diplomacy=campaign && number(argv[6],0,1);
    if(trace) {
        if(count!=1) throw std::invalid_argument("trace requires exactly one episode");
        Game game(seed,societies,bonus,combat);
        snapshot(std::cout,seed,game);
        for(int i=0;i<rounds;i++) {
            game.step(policy);
            snapshot(std::cout,seed,game);
        }
        return 0;
    }
    std::vector<std::string> rows(count);
    std::atomic<int> next{0};
    std::mutex lock;
    std::exception_ptr error;
    auto start=std::chrono::steady_clock::now();
    auto worker=[&]() {
        int i=0;
        try {
            while((i=next.fetch_add(1))<count) {
                std::ostringstream out;
                if(campaign) {
                    auto match=std::make_unique<Campaign>(seed+i,focus,diplomacy,bonus,rules);
                    CapitalAudit audit;
                    FieldLog log;
                    Result result;
                    do {
                        result=match->step(rounds,field?&log:nullptr);
                        if(study) audit.sample(match->game);
                    } while(result.reason==Finish::Running);
                    metrics(out,seed+i,match->game);
                    const auto& v=match->game.players[0];
                    constexpr const char* names[]={"running","science","culture","region","draw","timeout"};
                    out<<','<<names[int(result.reason)]<<','<<result.winner<<','<<v.era<<','
                       <<v.culture<<','<<v.gold<<','<<v.launches<<','<<v.festivals<<','
                       <<v.treaties<<','<<v.seen_final_project.count()<<','<<result.player_finished;
                    if(study) audit.write(out,match->game);
                    if(field) log.write(out);
                } else {
                    Game game(seed+i,societies,bonus,combat);
                    for(int t=0;t<rounds;t++) game.step(policy);
                    metrics(out,seed+i,game);
                }
                rows[i]=out.str();
            }
        } catch(const std::exception& e) {
            std::lock_guard guard(lock);
            if(!error) error=std::make_exception_ptr(
                std::runtime_error("seed "+std::to_string(seed+i)+": "+e.what()));
            next=count;
        }
    };
    {
        std::vector<std::jthread> pool;
        for(int j=0;j<std::min(threads,count);j++) pool.emplace_back(worker);
    }
    if(error) std::rethrow_exception(error);
    double seconds=std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count();
    std::cout<<"seed,turn,cities,second_city,population,supply,knowledge,guards,"
               "seen,contacts,warnings,raids,losses,breaches,cleared,improvements,interceptions,failed_sites,first_warning,first_raid,joined_turn,first_war,battles,fallen,taken,ceded,eliminated,survived,home_held,region_held,society";
    if(campaign) std::cout<<",reason,winner,era,culture,gold,launches,festivals,treaties,threats_seen,player_finished";
    if(field) std::cout<<",selected,route,adjacent,siege,first_capture,first_loss,retaken,target_turns,disconnected,"
                         "attack_turns,defense_turns,muster_turns,group_turns,retreat_turns,hold_turns,reserve_turns,"
                         "paid,towns50,pop50,reversals,recoveries,attempts,blocked,displaced,no_bypass,diversions";
    if(study) std::cout<<",capitals_seen,peak_held,seats_seen_all,seats_held_two,seats_held_three,seats_held_four,seats_ready";
    std::cout<<'\n';
    for(auto& row:rows) std::cout<<row<<'\n';
    std::cerr<<seconds<<'\n';
} catch(const std::exception& e) {
    std::cerr<<e.what()<<'\n';
    return 1;
}
