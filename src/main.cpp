#include "gap.hpp"
#include "border_log.hpp"
#include "study.hpp"
#include "joint.hpp"
#include "declare.hpp"
#include "culture_log.hpp"
#include "voyage_log.hpp"
#include "tourism_log.hpp"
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

static std::vector<Strategy> read_strategies(int maps) {
    std::vector<Strategy> plans;
    for(std::string line;std::getline(std::cin,line);) {
        std::istringstream input(line);
        std::string a,b,c,d,e,f,g,extra;
        if(!(input>>a>>b>>c>>d>>e>>f>>g) || input>>extra)
            throw std::invalid_argument("expected declare recruit reserve army defense science opening");
        plans.push_back({number(a,1,max_cities),number(b,1,max_cities),
            number(c,0,200),number(d,1,max_squads),number(e,1,width+height),
            number(f,0,100),Policy(number(g,0,2))});
        if(plans.size()>100000u/maps) throw std::invalid_argument("too many search episodes");
    }
    if(plans.empty()) throw std::invalid_argument("no strategies");
    return plans;
}

// Exploration coins are supplied independently of map generation. A frozen
// policy receives the same three splits on every episode, never a seed.
static std::vector<ChoicePolicy> read_choices(int maps,int features) {
    std::string line,mode,token,extra;
    if(!std::getline(std::cin,line)) throw std::invalid_argument("missing choice policy");
    std::istringstream in(line);
    in>>mode;
    if(mode=="coins") {
        if(!(in>>token) || in>>extra || token.size()!=size_t(maps) ||
           token.find_first_not_of("01")!=std::string::npos)
            throw std::invalid_argument("expected one exploration coin per map");
        std::vector<ChoicePolicy> policies(maps);
        for(int i=0;i<maps;++i)
            policies[i].voters.fill({0,-1,token[i]=='1'});
        return policies;
    }
    if(mode!="vote") throw std::invalid_argument("expected coins or vote");
    ChoicePolicy policy;
    for(auto& voter:policy.voters) {
        std::string f,c,a;
        if(!(in>>f>>c>>a)) throw std::invalid_argument("expected three policy splits");
        voter={number(f,0,features-1),number(c,-1000000,1000000),
               bool(number(a,0,1))};
    }
    if(in>>extra) throw std::invalid_argument("unexpected choice data");
    return {policy};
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
    bool search=argc>1 && std::string_view(argv[1])=="search";
    bool first=argc>1 && std::string_view(argv[1])=="first";
    bool once=argc>1 && std::string_view(argv[1])=="once";
    bool culture_log=argc>1 && std::string_view(argv[1])=="culture";
    bool mute=argc>1 && std::string_view(argv[1])=="tourism-zero";
    // A diagnostic onset only. This never changes contact or the policy's view.
    std::string_view mode=argc>1?argv[1]:"";
    int reach=mode.starts_with("reach-")?number(mode.substr(6),1,200):0;
    bool voyage_view=mode=="voyage-view";
    constexpr std::string_view prefix="writer-pool-";
    bool pool_mode=mode.starts_with(prefix);
    WriterRace::Pool pool=WriterRace::candidates;
    if(pool_mode) {
        auto rest=mode.substr(prefix.size());
        for(size_t k=0;k<pool.size();++k) {
            auto comma=rest.find(',');
            if((comma==rest.npos)!=(k+1==pool.size())) throw std::invalid_argument("expected seven era counts");
            pool[k]=number(rest.substr(0,comma),0,100);
            if(comma!=rest.npos) rest.remove_prefix(comma+1);
        }
    }
    bool writers=pool_mode || mode=="writers" || mode=="writers-auto";
    bool audit_tourism=writers || mode=="tourism-log";
    bool trade=audit_tourism || mode=="trade" || mode=="trade-control";
    bool sailing=trade || voyage_view || mode=="voyage";
    bool voyage=sailing || mode=="voyage-land";
    bool tourism=voyage || reach || mute || (argc>1 && std::string_view(argv[1])=="tourism");
    bool follow=tourism || culture_log || once || (argc>1 && std::string_view(argv[1])=="follow");
    bool declare=follow || (argc>1 && std::string_view(argv[1])=="declare");
    bool gates=declare || (argc>1 && std::string_view(argv[1])=="gates");
    bool outbreak=gates || (argc>1 && std::string_view(argv[1])=="outbreak");
    bool mobilize=outbreak || (argc>1 && std::string_view(argv[1])=="mobilize");
    bool recruit=mobilize || (argc>1 && std::string_view(argv[1])=="recruit");
    bool joint=first || recruit || (argc>1 && std::string_view(argv[1])=="joint");
    bool opportunity=argc>1 && std::string_view(argv[1])=="opportunity";
    bool expansion=argc>1 && std::string_view(argv[1])=="expand";
    bool audit50=argc>1 && std::string_view(argv[1])=="timing50";
    bool timing=audit50 || (argc>1 && std::string_view(argv[1])=="timing");
    bool choice=timing || (argc>1 && std::string_view(argv[1])=="choice");
    int features=timing?int(std::size(feature_names)):choice_features;
    int decision_turn=choice_turn;
    Intervention intervention=Intervention::Route;
    int scales=mode.starts_with("scale-")?number(mode.substr(6),0,3):-1;
    bool border_view=mode=="border-view";
    int border=border_view?3:mode.starts_with("border-")?number(mode.substr(7),0,3):-1;
    bool clocked=mode=="resort-clock" || border>=0;
    int coast=clocked?int(CoastMode::BuiltAppeal):mode.starts_with("resort-")?number(mode.substr(7),1,4):0;
    bool gap=mode=="gap" || scales>=0 || coast;
    int parity=gap?3:mode.starts_with("parity-")?number(mode.substr(7),0,3):-1;
    bool arena=parity>=0 || joint || opportunity || expansion || choice || (argc>1 && std::string_view(argv[1])=="arena");
    bool campaign=arena || search || field || study || (argc>1 && std::string_view(argv[1])=="campaign");
    if(campaign) { argc--; argv++; }
    Rules rules;
    rules.reach_from=reach;
    rules.compete=pool_mode || mode=="writers";
    if(trade) rules.commerce=mode=="trade-control"?TradeMode::Control:TradeMode::Plus;
    if(tourism) rules.tourism=mute?TourismMode::MuteHome:TourismMode::Normal;
    if(parity>=0) {
        rules.compete=true;
        rules.tourism=TourismMode::Normal;
        rules.commerce=TradeMode::Plus;
    }
    int view_turn=0;
    Window window;
    bool intervene=false;
    int joint_mode=0;
    bool facilities=false;
    if(arena) {
        if(joint) {
            if(argc!=10) throw std::invalid_argument(
                "usage: frontier joint FIRST_SEED MAPS THREADS BONUS ROTATION CULTURE_PCT END FACILITIES SCOPE");
            window={OpportunityRun::start,number(argv[7],60,OpportunityRun::last),ExpansionMode::Fixed};
            facilities=number(argv[8],0,1);
            joint_mode=number(argv[9],first?2:0,3);
            if(first && facilities) throw std::invalid_argument("first requires the fixed priority");
            audit50=true;
            argc-=3;
        }
        if(opportunity) {
            if(argc!=9) throw std::invalid_argument(
                "usage: frontier opportunity FIRST_SEED MAPS THREADS BONUS ROTATION CULTURE_PCT END INTERVENE");
            window={OpportunityRun::start,number(argv[7],60,OpportunityRun::last),ExpansionMode::Fixed};
            intervene=number(argv[8],0,1);
            audit50=true;
            argc-=2;
        }
        if(expansion) {
            if(argc!=10) throw std::invalid_argument(
                "usage: frontier expand FIRST_SEED MAPS THREADS BONUS ROTATION CULTURE_PCT START END MODE");
            window.start=number(argv[7],1,189);
            window.end=number(argv[8],window.start+1,190);
            window.mode=ExpansionMode(number(argv[9],0,3));
            argc-=3;
            audit50=true;
        }
        if(timing) {
            if(argc!=9) throw std::invalid_argument(
                "usage: frontier timing FIRST_SEED MAPS THREADS BONUS ROTATION CULTURE_PCT TURN EFFECT < policy_and_lineup.txt");
            decision_turn=number(argv[7],0,199);
            intervention=Intervention(number(argv[8],0,int(Intervention::None)-1));
            argc-=2;
        }
        if(choice && argc!=7) throw std::invalid_argument(
            "usage: frontier choice FIRST_SEED MAPS THREADS BONUS ROTATION CULTURE_PCT < policy_and_lineup.txt");
        if(argc!=7 && argc!=8) throw std::invalid_argument(
            "usage: frontier arena FIRST_SEED MAPS THREADS BONUS ROTATION CULTURE_PCT [VIEW_TURN] < lineup.txt");
        rules.rotation=number(argv[5],0,majors-1);
        rules.culture_pct=number(argv[6],50,200);
        if(argc==8) view_turn=number(argv[7],1,200);
    } else if(search) {
        if(argc!=4) throw std::invalid_argument("usage: frontier search FIRST_SEED MAPS THREADS < plans.txt");
    } else if(field) {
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
    if(border_view && count!=1) throw std::invalid_argument("border-view requires one map");
    if(voyage_view && count!=1) throw std::invalid_argument("voyage-view requires one map");
    int maps=count;
    std::vector<Strategy> plans;
    if(search) {
        plans=read_strategies(maps);
        count=maps*int(plans.size());
    }
    std::vector<ChoicePolicy> policies;
    std::array<std::vector<ChoicePolicy>,2> expansion_rules;
    if(intervene || window.mode==ExpansionMode::Learned) {
        int inputs=intervene?int(OpportunityView{}.size()):int(std::size(expansion_names));
        for(auto& stage:expansion_rules) stage=read_choices(maps,inputs);
    }
    if(first) {
        policies=read_choices(maps,int(OpportunityView{}.size()));
        if(policies.size()!=1) throw std::invalid_argument("first requires a single shared policy");
    }
    if(mobilize) {
        policies=read_choices(maps,declare?int(std::size(declare_names)):int(std::size(mobilize_names)));
        if(policies.size()!=1 || joint_mode!=3 || facilities)
            throw std::invalid_argument("mobilize requires one shared rule and joint starts for all");
    }
    if(choice) policies=read_choices(maps,features);
    if(arena) {
        plans=read_strategies(1);
        if(plans.size()!=1 && plans.size()!=majors)
            throw std::invalid_argument("expected 1 or 8 strategies");
        if(parity>=0 && (plans.size()!=majors || view_turn || number(argv[4],0,100)!=0))
            throw std::invalid_argument("parity requires eight strategies, zero bonus and no view");
        if(declare && plans[0].declare_at!=5)
            throw std::invalid_argument("declare starts with a five-city declaration threshold");
        if(mobilize && plans[0].recruit_at!=4)
            throw std::invalid_argument("mobilize starts with a four-city strategy");
        if(view_turn && maps!=1) throw std::invalid_argument("view requires one map");
    }
    int rounds=(search || arena)?200:number(argv[3],1,250);
    int threads=number(argv[(search || arena)?3:4],1,64);
    bool societies=campaign || number(argv[5],0,1);
    Policy policy=campaign?Policy::Adaptive:Policy(number(argv[6],0,2));
    bool trace=!campaign && number(argv[7],0,1);
    int bonus=arena?number(argv[4],0,100):search?30:number(argv[campaign?7:8],0,100);
    bool combat=campaign || argc==9 || number(argv[9],0,1);
    Focus focus=campaign && !search && !arena?Focus(number(argv[5],0,1)):Focus::Science;
    bool diplomacy=arena || search || (campaign && number(argv[6],0,1));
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
                    int map_seed=seed+i%maps;
                    auto match=std::make_unique<Campaign>(map_seed,focus,diplomacy,bonus,rules);
                    if(search) match->game.strategies[0]=plans[i/maps];
                    if(arena) {
                        for(size_t seat=0;seat<plans.size();++seat)
                            match->game.strategies[seat]=plans[seat];
                    }
                    if(pool_mode) match->tourism.writers.pool=pool;
                    VoyageLog journey;
                    TourismLog ledger;
                    GapLog gaps;
                    ResortClock clock;
                    BorderLog plots;
                    if(border>=0) match->game.enable_borders(border);
                    if(border_view) {
                        out<<'[';
                        BorderLog::frame(out,match->game.players[0]);
                    }
                    match->game.coast_mode=CoastMode(coast);
                    match->game.navigation.enabled=sailing;
                    if(scales>=0) {
                        match->tourism.unscaled_home=scales&1;
                        match->tourism.unscaled_away=scales&2;
                    }
                    if(parity>=0) {
                        match->tourism.writers.pool={5,4,5,5,6,2,2};
                        match->tourism.all_trade=parity&2;
                        for(int j=0;j<majors;++j)
                            match->game.navigator(j).enabled=!j || (parity&1);
                    }
                    if(voyage_view) {
                        out<<'[';
                        journey.frame(out,*match);
                    }
                    CapitalAudit audit;
                    CultureLog culture;
                    FieldLog log;
                    OutbreakLog declarations;
                    if(outbreak) log.outbreak=&declarations;
                    DeclarationLog limits;
                    if(gates) log.declaration=&limits;
                    Result result;
                    Decision decision;
                    limits.follow=follow;
                    Declare attack;
                    attack.once=once;
                    auto& training=attack.training;
                    if(declare) attack.policy=policies[0];
                    else if(mobilize) training.policy=policies[0];
                    if(once) attack.policy.voters.fill({0,-1,true});
                    TrainingPolicy* hook=mobilize?&training:nullptr;
                    if(declare) hook=&attack;
                    ExpansionRun trial;
                    std::optional<JointRun> simultaneous;
                    if(joint) simultaneous.emplace(joint_mode,window.end,facilities);
                    FirstChoice selection;
                    if(first) {
                        selection.policy=policies.front();
                        simultaneous->seats[0].first=&selection;
                    }
                    OpportunityRun event;
                    event.end=window.end;
                    event.intervene=intervene;
                    if(intervene || window.mode==ExpansionMode::Learned) {
                        for(int j=0;j<2;++j) {
                            const auto& stage=expansion_rules[j];
                            event.rules[j]=stage[stage.size()==1?0:i];
                        }
                    }
                    CivilianPolicy* policy_hook=opportunity?&event:nullptr;
                    if(joint) policy_hook=&*simultaneous;
                    std::array<int,4> progress{};
                    do {
                        if(expansion || opportunity || joint) trial.before(match->game,window,event.rules);
                        if(choice && match->game.round==decision_turn)
                            decision.apply(*match,policies[policies.size()==1?0:i],decision_turn,intervention);
                        if(border>=0) plots.before(match->game);
                        if(clocked) clock.before(match->game);
                        result=match->step(rounds,(field || search || recruit)?&log:nullptr,policy_hook,
                                           hook);
                        if(audit50 && match->game.round==50) {
                            const auto& v=match->game.players[0];
                            if(expansion || joint) trial.losses={v.ceded,v.fallen,v.losses,v.breaches};
                            if(!v.eliminated)
                                progress={int(v.cities.size()),v.population,v.improvements,v.supply};
                        }
                        if(voyage) journey.sample(*match);
                        if(clocked) clock.after(*match);
                        if(border_view && (match->game.round%25==0 || result.reason!=Finish::Running)) {
                            out<<',';
                            BorderLog::frame(out,match->game.players[0]);
                        }
                        if(gap) gaps.sample(match->tourism,match->game.round);
                        if(audit_tourism) ledger.sample(match->tourism,match->game.round);
                        if(voyage_view) {
                            out<<',';
                            journey.frame(out,*match);
                        }
                        if(culture_log) culture.sample(*match);
                        if(study) audit.sample(match->game);
                    } while(result.reason==Finish::Running && match->game.round!=view_turn);
                    if(voyage_view || border_view) {
                        out<<']';
                        rows[i]=out.str();
                        continue;
                    }
                    if(view_turn) {
                        snapshot(out,map_seed,match->game);
                        rows[i]=out.str();
                        continue;
                    }
                    metrics(out,map_seed,match->game);
                    const auto& v=match->game.players[0];
                    constexpr const char* names[]={"running","science","culture","region","draw","timeout"};
                    out<<','<<names[int(result.reason)]<<','<<result.winner<<','<<v.era<<','
                       <<v.culture<<','<<v.gold<<','<<v.launches<<','<<v.festivals<<','
                       <<v.treaties<<','<<v.seen_final_project.count()<<','<<result.player_finished;
                    if(choice) {
                        out<<','<<decision.action;
                        for(int j=0;j<features;++j) out<<','<<decision.x[j];
                    }
                    if(audit50) for(int value:progress) out<<','<<value;
                    if(expansion || joint) for(int value:trial.losses) out<<','<<value;
                    if(joint) simultaneous->write(out);
                    if(recruit) log.write_recruit(out);
                    if(mobilize) {
                        out<<','<<training.choice;
                        for(int value:training.view) out<<','<<value;
                        if(outbreak) declarations.write(out);
                        if(gates) limits.write(out);
                        if(declare) {
                            out<<','<<attack.choice;
                            for(int value:attack.view) out<<','<<value;
                            if(follow) for(int value:{limits.first_target,limits.next_four,limits.next_target,
                                                       limits.next_wars,limits.sent_four,limits.next_sent})
                                out<<','<<value;
                        }
                    }
                    if(culture_log) culture.write(out);
                    if(tourism) match->tourism.write(out,match->game);
                    if(voyage) journey.write(out,match->game.navigation);
                    if(trade) match->tourism.trade.write(out);
                    if(audit_tourism) ledger.write(out);
                    if(writers) match->tourism.writers.write(out,match->game,rules.compete);
                    if(parity>=0) for(int j=0;j<majors;++j) {
                        auto& g=match->game;
                        out<<','<<g.world.starts[j]<<','<<g.navigator(j).embark
                           <<','<<match->tourism.merchant(j).first<<','<<g.players[j].known.count();
                    }
                    if(gap) gaps.write(out,match->tourism);
                    if(coast) for(const auto& player:match->game.players)
                        out<<','<<player.resort_starts<<','<<player.resort_completions
                           <<','<<match->tourism.site_turns[player.id];
                    if(clocked) clock.write(out);
                    if(border>=0) plots.write(out,match->game);
                    if(pool_mode) out<<','<<match->tourism.writers.second;
                    if(first) {
                        out<<','<<selection.action;
                        for(int v:selection.view) out<<','<<v;
                    }
                    if(expansion) {
                        for(int j=0;j<2;++j) {
                            out<<','<<trial.actions[j];
                            for(int value:trial.states[j]) out<<','<<value;
                        }
                    }
                    if(opportunity) event.write(out);
                    if(study) audit.write(out,match->game);
                    if(field || search) log.write(out);
                    if(search) out<<','<<i/maps<<','<<log.first_declaration;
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
                std::runtime_error("seed "+std::to_string(seed+i%maps)+": "+e.what()));
            next=count;
        }
    };
    {
        std::vector<std::jthread> pool;
        for(int j=0;j<std::min(threads,count);j++) pool.emplace_back(worker);
    }
    if(error) std::rethrow_exception(error);
    if(view_turn || voyage_view || border_view) {
        std::cout<<rows.front();
        return 0;
    }
    double seconds=std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count();
    std::cout<<"seed,turn,cities,second_city,population,supply,knowledge,guards,"
               "seen,contacts,warnings,raids,losses,breaches,cleared,improvements,interceptions,failed_sites,first_warning,first_raid,joined_turn,first_war,battles,fallen,taken,ceded,eliminated,survived,home_held,region_held,society";
    if(campaign) std::cout<<",reason,winner,era,culture,gold,launches,festivals,treaties,threats_seen,player_finished";
    if(field || search) std::cout<<",selected,route,adjacent,siege,first_capture,first_loss,retaken,target_turns,disconnected,"
                         "attack_turns,defense_turns,muster_turns,group_turns,retreat_turns,hold_turns,reserve_turns,"
                         "paid,towns50,pop50,reversals,recoveries,attempts,blocked,displaced,no_bypass,diversions";
    if(search) std::cout<<",candidate,first_declaration";
    if(choice) {
        std::cout<<",action";
        for(int j=0;j<features;++j) std::cout<<",obs_"<<feature_names[j];
    }
    if(audit50) std::cout<<",cities50,population50,improvements50,supply50";
    if(expansion || joint) std::cout<<",ceded50,fallen50,losses50,breaches50";
    if(joint) for(int i=0;i<majors;++i) std::cout<<",eligible"<<i<<",joint"<<i;
    if(expansion) {
        for(int j=0;j<2;++j) {
            std::cout<<",keep"<<j;
            for(auto name:expansion_names) std::cout<<",s"<<j<<'_'<<name;
        }
    }
    if(recruit) std::cout<<",first_muster,muster_count,first_peace_muster,peace_towns,peace_count,"
                         "first_four,combined_turn,combined_supply";
    if(mobilize) {
        std::cout<<",threshold";
        for(auto name:mobilize_names) std::cout<<",obs_"<<name;
        if(outbreak) std::cout<<",first_out,first_in,opening,opponents,own,incoming,reciprocal,first_multi,"
                                "sent50,received50,failed_out50,failed_in50,starts50,mutual50";
        if(gates) std::cout<<",opportunity,ready_army,ready_wars,ready_supply,ready_range,first_out_towns,opening_army";
    }
    if(declare) {
        std::cout<<",declare_choice";
        for(auto name:declare_names) std::cout<<",declare_"<<name;
        if(follow) std::cout<<",first_target,next_four,next_target,next_wars,sent_four,next_sent";
    }
    if(culture_log) CultureLog::header(std::cout);
    if(tourism) Tourism::header(std::cout);
    if(voyage) VoyageLog::header(std::cout);
    if(trade) TradeRoute::header(std::cout);
    if(audit_tourism) TourismLog::header(std::cout);
    if(writers) WriterRace::header(std::cout);
    if(parity>=0) for(int j=0;j<majors;++j)
        for(auto key:{"spawn","embark","route","known"}) std::cout<<','<<key<<j;
    if(gap) GapLog::header(std::cout);
    if(coast) for(int j=0;j<majors;++j)
        std::cout<<",starts"<<j<<",built"<<j<<",active"<<j;
    if(clocked) ResortClock::header(std::cout);
    if(border>=0) BorderLog::header(std::cout);
    if(pool_mode) std::cout<<",writer_second";
    if(first) {
        std::cout<<",first_action";
        for(auto k:expansion_names) std::cout<<",first_obs_"<<k;
        for(auto k:opportunity_extra) std::cout<<",first_obs_"<<k;
    }
    if(opportunity) OpportunityRun::header(std::cout);
    if(study) std::cout<<",capitals_seen,peak_held,seats_seen_all,seats_held_two,seats_held_three,seats_held_four,seats_ready";
    std::cout<<'\n';
    for(auto& row:rows) std::cout<<row<<'\n';
    std::cerr<<seconds<<'\n';
} catch(const std::exception& e) {
    std::cerr<<e.what()<<'\n';
    return 1;
}
