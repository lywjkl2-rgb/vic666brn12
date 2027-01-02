#include "border_log.hpp"
#include "study.hpp"
#include "joint.hpp"
#include "declare.hpp"
#include "culture_log.hpp"
#include "voyage_log.hpp"
#include "tourism_log.hpp"
#include <iostream>
#include <memory>
#include <set>

using namespace lab;
#define CHECK(cond) do { if(!(cond)) throw std::runtime_error(#cond); } while(false)

void geography() {
    CHECK(distance(tile(0,15),tile(83,15))==1);
    for(int p=0;p<cells;p++) {
        for(int q:geometry.adjacent[p]) if(q>=0) CHECK(distance(p,q)==1);
        for(int q:geometry.sight[p]) CHECK(distance(p,q)<=2);
        if(p/width>=2 && p/width<height-2) CHECK(geometry.sight[p].size()==19);
    }
    std::set<int> sectors;
    for(int seed=0;seed<100;seed++) {
        World world(seed);
        int features[7]={};
        for(auto t:world.tiles) {
            if(t.feature!=Empty) CHECK(t.land!=Sea);
            features[t.feature]++;
        }
        CHECK(features[Capital]==8 && features[League]==12 && features[Camp]==32);
        int start=world.starts[0];
        sectors.insert(start%width/(width/2)+2*(start/width/(height/4+1)));
    }
    CHECK(sectors.size()==8);
}

void fog() {
    Game g(42);
    auto& v=g.players[0];
    int q=0;
    while(v.known[q] || g.world.tiles[q].feature!=Empty) q++;
    Player prior=v;
    g.world.tiles[q]={Ridge,Town,6};
    g.observe(v);
    CHECK(v==prior);
    CHECK(decide(v,Policy::Adaptive)==decide(prior,Policy::Adaptive));
    int origin=v.scout;
    v.scout=q;
    g.observe(v);
    CHECK(v.visible[q] && v.memory[q].owner==6);
    v.scout=origin;
    g.world.tiles[q].owner=2;
    g.observe(v);
    CHECK(!v.visible[q] && v.memory[q].owner==6);
    v.scout=q;
    g.observe(v);
    CHECK(v.memory[q].owner==2);
}

void hidden_conflict() {
    Game g(99);
    auto& v=g.players[0];
    int origin=v.scout;
    int p=tile(origin%width+5,origin/width);
    for(int j=0;j<=5;j++) {
        int q=tile(origin%width+j,origin/width);
        if(j) g.world.tiles[q]={Plain,Empty,-1};
        v.scout=q;
        g.observe(v);
    }
    v.scout=origin;
    v.supply=50;
    g.observe(v);
    Game other=g;
    auto& w=other.players[0];
    other.world.tiles[p]={Plain,Town,3};
    other.patrols[0].pos=p;
    other.patrols[0].target=origin;
    other.observe(w);
    CHECK(w==v);
    CHECK(decide(w,Policy::Expansion)==decide(v,Policy::Expansion));
    Action a;
    a.site=p;
    other.execute(w,a);
    g.execute(v,a);
    CHECK(w==v && w.settler.pos==origin && !w.blocked[p]);
    for(int i=0;i<5;i++) other.advance_settler(w);
    CHECK(w.settler.pos==p && w.cities.size()==1);
    other.advance_settler(w);
    CHECK(w.failed_sites==1 && w.blocked[p] && w.settler.pos==-1);
    CHECK(w.memory[p]==v.memory[p]);
}

void transit() {
    Game g(100);
    auto& v=g.players[0];
    int start=v.scout, mid=geometry.adjacent[start][0], end=geometry.adjacent[mid][0];
    g.world.tiles[start].land=Plain;
    g.world.tiles[mid]={Ridge,Empty,-1};
    g.world.tiles[end]={Plain,Empty,-1};
    g.observe(v);
    CHECK(v.visible[mid] && !v.visible[end]);
    v.known.reset();
    v.known.set(start);
    v.known.set(end);
    v.memory[end]=g.world.tiles[end];
    CHECK(dispatch(v,end).pos==-1);
    v.known.set(mid);
    v.settler=dispatch(v,end);
    CHECK(v.settler.route.size()==2);
    g.advance_settler(v);
    CHECK(v.settler.pos==mid);
    g.advance_settler(v);
    CHECK(v.settler.pos==mid);
    g.advance_settler(v);
    CHECK(v.settler.pos==end);
    v.supply=builder_cost;
    g.advance_builder(v,mid);
    CHECK(v.builder==mid && v.supply==0);
    for(int i=0;i<3;i++) g.advance_builder(v,-1);
    CHECK(v.improvements==1 && v.improved[mid] && v.builder==-1);
    Game zero(100,true,0);
    g.grow(g.players[1]);
    zero.grow(zero.players[1]);
    CHECK(g.players[1].supply*100+g.players[1].bonus_credit==130*zero.players[1].supply);
}

void mechanic_checks() {
    Game g(1);
    auto& v=g.players[0];
    int target=v.scout;
    for(auto& t:g.world.tiles) t=Tile{};
    int base=tile(target%width-4,target/width);
    for(int j=0;j<4;j++) g.world.tiles[tile(base%width+j,base/width)]={Plain,Empty,-1};
    g.world.tiles[base].feature=Camp;
    g.world.tiles[target]={Plain,Capital,0};
    g.world.bases[0]=base;
    auto& patrol=g.patrols[0];
    for(int i=1;i<=3;i++) { g.round=i; g.advance_patrols(); }
    CHECK(patrol.phase==Phase::Return && patrol.length==2);
    g.observe(v);
    CHECK(v.warnings==1 && v.first_warning==3);
    auto seen=v;
    patrol.target=-1;
    g.observe(v);
    CHECK(v==seen);
    patrol.target=target;
    Game intercepted=g;
    auto& scout=intercepted.players[0];
    scout.scout=intercepted.patrols[0].pos;
    intercepted.execute(scout,{});
    CHECK(scout.interceptions==1 && intercepted.patrols[0].phase==Phase::Rest);
    for(int i=4;i<=10;i++) {
        g.round=intercepted.round=i;
        g.advance_patrols();
        intercepted.advance_patrols();
        if(i==6) CHECK(patrol.pos==base && patrol.phase==Phase::Muster);
        if(i==8) CHECK(patrol.phase==Phase::Assault);
    }
    CHECK(!scout.raids && v.raids==1 && v.first_raid==10 && v.breaches==1);
    v.scout=base;
    v.guards=1;
    g.execute(v,{});
    CHECK(v.cleared==1 && v.invitations & (1<<Vanguard));
    g.execute(v,decide(v,Policy::Watch));
    CHECK(v.order==Vanguard && !v.invitations);
    g.invite(v,Trade);
    CHECK(!v.invitations);
}

void military_visibility() {
    Game a(43);
    auto& p=a.players[0];
    auto& enemy=a.players[1];
    p.supply=80;
    Player old=p;
    enemy.troops[0]={enemy.home,5,0};
    a.observe(p);
    CHECK(p==old && plan_war(p,Policy::Adaptive)==plan_war(old,Policy::Adaptive));
    int point=geometry.adjacent[p.home][0];
    a.world.tiles[point].land=Plain;
    enemy.troops[0].pos=point;
    a.observe(p);
    CHECK(p.rivals.size()==1 && p.rivals[0].pos==point);
    enemy.troops[0].pos=enemy.home;
    a.observe(p);
    CHECK(p.rivals.empty());
    p.scout=enemy.home;
    a.observe(p);
    p.scout=p.home;
    a.observe(p);
    CHECK(!p.visible[enemy.home] && p.memory[enemy.home].owner==enemy.id);
    old=p;
    a.world.tiles[enemy.home].owner=4;
    enemy.troops[0].hp=1;
    a.observe(p);
    CHECK(p==old && plan_war(p,Policy::Watch)==plan_war(old,Policy::Watch));
}

void siege() {
    Game g(12);
    auto& a=g.players[0];
    auto& b=*std::min_element(g.players.begin()+1,g.players.end(),[&](auto& x,auto& y) {
        return distance(a.home,x.home)<distance(a.home,y.home);
    });
    CHECK(distance(a.home,b.home)<=18);
    int city=b.home, near=geometry.adjacent[city][0];
    g.world.tiles[near].land=Plain;
    g.world.tiles[city].land=Plain;
    a.troops[0]={near,5,0};
    b.troops[0]={city,2,0};
    b.guards=0;
    b.population=3;
    b.settler.pos=city;
    g.observe(a);
    Move strike{city,b.id};
    auto resolve=[&](int turn){
        g.conflict.resolve(g.world,g.players,a,a.troops[0],strike,turn);
    };
    resolve(1);
    CHECK(!a.battles && b.troops[0].hp==2);
    auto orders=plan_war(a,Policy::Adaptive);
    CHECK(orders.declare_on==b.id && orders.moves[0]==strike);
    Conflict::declare(a,b,2);
    CHECK(a.first_war==2 && b.wars[a.id]);
    resolve(2);
    CHECK(b.fallen==1 && a.troops[0].hp==3 && !a.taken);
    resolve(3);
    resolve(4);
    CHECK(!a.taken);
    resolve(5);
    CHECK(a.fallen==1 && !a.taken);
    a.troops[0]={near,5,0};
    resolve(6);
    CHECK(a.taken==1 && b.ceded==1 && b.eliminated==6);
    CHECK(a.second_city==6 && a.population==4 && !b.population);
    CHECK(g.world.tiles[city].owner==a.id && b.cities.empty());
    CHECK(b.settler.pos<0 && b.scout<0 && b.visible.none());
    CHECK(b.memory[city].owner==a.id && b.rivals.empty());
    g.round=6;
    g.step(Policy::Watch);
    CHECK(b.round==7 && !b.supply && !b.population && b.visible.none());
    for(int x:g.world.starts) if((x%width<width/2)==(a.home%width<width/2)) {
        if(std::find(a.cities.begin(),a.cities.end(),x)==a.cities.end())
            a.cities.push_back(x);
        a.memory[x]={Plain,Capital,a.id};
    }
    CHECK(controls_region(a));
}

void battle_invariants() {
    int captures=0, eliminations=0;
    for(int seed=42;seed<242;seed++) {
        Game g(seed);
        for(int turn=1;turn<=100;turn++) {
            g.step(Policy::Adaptive);
            int held=0, taken=0, ceded=0;
            std::bitset<cells> claimed;
            for(auto& v:g.players) {
                CHECK(bool(v.eliminated)==v.cities.empty());
                CHECK(v.population>=int(v.cities.size()));
                for(int p:v.cities) {
                    CHECK(!claimed[p] && g.world.tiles[p].owner==v.id);
                    claimed.set(p);
                    held++;
                }
                for(auto& u:v.troops) if(u.hp) {
                    CHECK(!v.eliminated && v.visible[u.pos]);
                    CHECK(g.world.tiles[u.pos].owner<0 || g.world.tiles[u.pos].owner==v.id);
                }
                for(auto& r:v.rivals) CHECK(v.visible[r.pos]);
                for(auto& other:g.players) CHECK(v.wars[other.id]==other.wars[v.id]);
                taken+=v.taken;
                ceded+=v.ceded;
                eliminations+=v.eliminated==turn;
            }
            CHECK(held>=majors && taken==ceded);
            if(turn==100) captures+=taken;
        }
    }
    CHECK(captures>0 && eliminations>0);
}

void replay_and_population() {
    std::set<Order> orders;
    for(int seed=0;seed<100;seed++) {
        Game a(seed), b(seed), off(seed,false);
        CHECK(a.world.tiles==off.world.tiles);
        for(int t=1;t<=50;t++) {
            a.step(Policy::Adaptive);
            b.step(Policy::Adaptive);
            off.step(Policy::Adaptive);
            CHECK(a.players==b.players && a.world.tiles==b.world.tiles && a.patrols==b.patrols && a.conflict.damage==b.conflict.damage && a.conflict.last_hit==b.conflict.last_hit);
            for(auto& v:off.players) CHECK(!v.invitations && v.order==Unaffiliated);
            for(auto& v:a.players) {
                CHECK(v.guards>=0 && v.food>=0 && v.supply>=0);
                CHECK(v.population>=int(v.cities.size()) && int(v.cities.size())<=max_cities+v.taken);
                CHECK(v.known.count()==v.discovered.size());
                CHECK((v.visible & ~v.known).none());
                CHECK(v.warnings==std::count_if(a.patrols.begin(),a.patrols.end(),
                    [&](auto r){return r.pos>=0 && v.visible[r.pos];}));
                for(int c:v.cities) {
                    CHECK(v.visible[c] && a.world.tiles[c].owner==v.id);
                    for(int q:geometry.sight[c]) if(q!=c) {
                        auto f=a.world.tiles[q].feature;
                        CHECK(f!=Town && f!=Capital && f!=League);
                    }
                }
                orders.insert(v.order);
            }
        }
    }
    CHECK(orders.size()==5);
}

void sail_technology() {
    Player v;
    Navigation nav;
    v.scout=tile(10,12);
    int coast=v.scout+1,deep=coast+1;
    v.known.set(v.scout).set(coast).set(deep);
    v.memory[v.scout].land=Plain;
    v.knowledge=179;
    nav.enabled=true;
    CHECK(!nav.can_enter(v,coast) && nav.direction(v,4)==4);
    v.knowledge=180;
    CHECK(known_coast(v,coast) && !known_coast(v,deep));
    CHECK(nav.can_enter(v,coast) && !nav.can_enter(v,deep));
    CHECK(nav.direction(v,4)==0);
    nav.moved(v,coast,22);
    v.scout=coast;
    v.knowledge=899;
    CHECK(!nav.can_enter(v,deep));
    v.knowledge=900;
    CHECK(nav.can_enter(v,deep) && !nav.can_enter(v,deep+1));
    CHECK(!nav.can_enter(v,-1) && !nav.can_enter(v,cells));
    nav.moved(v,deep,63);
    v.scout=deep;
    nav.observed(v,63);
    CHECK(nav.ocean==63 && nav.embark==22 && nav.sea_steps==2);
    v.memory[deep+1].land=Grove;
    v.known.set(deep+1);
    CHECK(nav.direction(v,-1)==0);
    nav.moved(v,deep+1,64);
    CHECK(nav.landed && !nav.can_enter(v,coast));
}

void sail_visibility() {
    auto a=std::make_unique<Game>(42);
    auto b=std::make_unique<Game>(*a);
    auto& v=a->players[0];
    auto& w=b->players[0];
    v.knowledge=w.knowledge=900;
    for(int p=0;p<cells;++p) if(!v.known[p]) {
        b->world.tiles[p].land=Plain;
        b->world.tiles[p].owner=3;
    }
    a->observe(v);
    b->observe(w);
    CHECK(v==w);
    Navigation first,second;
    first.enabled=second.enabled=true;
    CHECK(first.direction(v,5)==second.direction(w,5));
    // Unknown tiles in the memory array must also be ignored.
    v.memory[v.scout].land=w.memory[w.scout].land=Sea;
    for(int p=0;p<cells;++p) if(!w.known[p]) w.memory[p].land=Ridge;
    CHECK(first.direction(v,5)==second.direction(w,5));
    CHECK(first.course==second.course);
}

void sail_movement() {
    auto g=std::make_unique<Game>(43);
    g->navigation.enabled=true;
    g->round=73;
    for(int i=0;i<2;++i) {
        auto& v=g->players[i];
        int p=v.scout;
        g->world.tiles[p+1]={};
        v.known.set(p+1);
        v.memory[p+1]={};
        v.knowledge=i?900:179;
        g->execute(v,Action{.heading=0});
        CHECK(v.scout==p);
        if(i) continue;
        v.knowledge=180;
        g->execute(v,Action{.heading=0});
        CHECK(v.scout==p+1 && v.scout_wait==0);
        g->world.tiles[p+2].land=Ridge;
        v.memory[p+2].land=Ridge;
        v.known.set(p+2);
        g->execute(v,Action{.heading=0});
        CHECK(v.scout==p+2 && v.scout_wait==1);
    }
}

void sail_history() {
    auto a=std::make_unique<Campaign>(2100000,Focus::Culture,true,0,Rules{.tourism=TourismMode::Normal});
    auto b=std::make_unique<Campaign>(2100000,Focus::Culture,true,0,Rules{.tourism=TourismMode::Normal});
    b->game.navigation.enabled=true;
    while(a->game.players[0].knowledge<180 && a->game.round<100) {
        CHECK(a->step(200)==b->step(200));
        CHECK(a->game.players==b->game.players && a->tourism.met==b->tourism.met);
    }
    CHECK(!b->game.navigation.embark);
    VoyageLog log;
    b->game.round=95;
    b->tourism.met[0].set(2).set(4).set(5).set(7);
    log.sample(*b);
    b->game.round=100;
    log.sample(*b);
    CHECK(log.fourth==95 && log.ever100>=4);
}

void tourism_links() {
    Tourism t;
    t.alive.set(0).set(1).set(2);
    t.met[0].set(1);
    t.met[1].set(0);
    t.sources[0].writing=15;
    t.sources[1].artifacts=7;
    t.sources[2].coast=4;
    t.sources[3].coast=9; // eliminated
    t.resolve({},TourismMode::Normal);
    CHECK(t.pressure[0][1]==15 && t.pressure[0][2]==0);
    t.resolve({},TourismMode::Normal,true);
    CHECK(t.pressure[0][1]==30 && t.pressure[1][0]==14);
    CHECK(t.pressure[0][2]==15 && t.pressure[2][0]==4);
    CHECK(t.pressure[1][2]==0 && t.pressure[2][1]==0);
    CHECK(!t.pressure[0][3] && !t.pressure[3][0] && !t.pressure[0][0]);
    CHECK(!t.met[0][2] && !t.met[2][0]);
    t.met[0].set(2);
    t.met[2].set(0);
    t.resolve({},TourismMode::Normal,true);
    CHECK(t.pressure[0][2]==30 && t.pressure[2][0]==8);
}

void tourism_onset() {
    auto g=std::make_unique<Game>(13);
    g->conflict.industry.resize(cells);
    for(auto& v:g->players) {
        auto& c=g->conflict.industry[v.home];
        c.theatre=true;
        c.writing_age=16;
        v.visible.reset();
        v.rivals.clear();
    }
    Tourism t;
    g->round=74;
    t.advance(*g,TourismMode::Normal,75);
    CHECK(t.pressure[0][1]==0 && !t.met[0].any());
    g->round=75;
    t.advance(*g,TourismMode::Normal,75);
    CHECK(t.pressure[0][1]==2 && t.pressure[1][0]==2 && !t.met[0].any());
    CHECK(!t.pressure[1][2]);
}

void reach_visibility() {
    auto t=std::make_unique<Campaign>(2100000,Focus::Culture,true,0,Rules{.tourism=TourismMode::Normal});
    auto r=std::make_unique<Campaign>(2100000,Focus::Culture,true,0,Rules{.tourism=TourismMode::Normal,.reach_from=75});
    std::array<std::array<int,majors>,majors> extra{};
    for(int turn=1;turn<=200;++turn) {
        auto a=t->step(200),b=r->step(200);
        CHECK(t->game.players==r->game.players && t->game.conflict.industry==r->game.conflict.industry);
        CHECK(t->tourism.met==r->tourism.met && t->tourism.sources==r->tourism.sources);
        const auto& s=t->tourism;
        for(int i=0;i<majors;++i) for(int j=0;j<majors;++j) {
            if(turn>=75 && s.alive[i] && s.alive[j] && !s.met[i][j] && (i==0)!=(j==0))
                extra[i][j]+=s.sources[i].total();
            CHECK(s.pressure[i][j]+extra[i][j]==r->tourism.pressure[i][j]);
        }
        if(a.reason!=Finish::Running || b.reason!=Finish::Running) break;
    }
    CHECK(r->tourism.foreign[0]>t->tourism.foreign[0]);
}

void border_growth() {
    CHECK(plot_cost(0)==5 && plot_cost(1)==8 && plot_cost(2)==13);
    auto match=std::make_unique<Campaign>(7,Focus::Culture,true);
    Game& g=match->game;
    g.enable_borders(2);
    auto& t=g.conflict.territory;
    auto& v=g.players[0];
    auto& city=g.conflict.industry[v.home];
    city.theatre=true;
    int before=v.owned.size();
    match->step(200);
    CHECK(t.cities[0].paid==1 && t.cities[0].credit==0);
    CHECK(v.culture==v.population/2+5 && int(v.owned.size())==before+1);
    int q=v.owned.back();
    CHECK(v.visible[q] && v.borders[q].ring==2 && t.parent[q]==v.home);
    CHECK(g.world.tiles[q].owner==-1 && !g.clear_site(q));
    match->step(200);
    CHECK(t.cities[0].credit==5 && t.cities[0].paid==1);
    match->step(200);
    CHECK(t.cities[0].credit==2 && t.cities[0].paid==2);
    CHECK(t.cities[1].paid==0);
}

void border_race() {
    auto g=std::make_unique<Game>(17);
    int left=tile(82,12), right=tile(2,12), mid=tile(0,12);
    for(int surplus:{0,1}) {
        auto& w=g->world;
        w.tiles.fill({Plain,Camp});
        w.tiles[left]={Plain,Capital,0};
        w.tiles[right]={Plain,Capital,1};
        for(int x=-1;x<=1;++x) w.tiles[tile(x,12)]={Plain};
        for(auto& v:g->players) {
            v.cities.clear(); v.owned.clear(); v.borders.clear();
        }
        g->players[0].cities={left};
        g->players[1].cities={right};
        Territory t;
        t.enable(w,g->players,1);
        t.expand(w,g->players,1,[&](int p){ return 5+surplus*(p==left); });
        int winner=surplus?0:1;
        CHECK(t.owner(w,mid)==winner && t.foreign_disputes==1 && t.disputes==1);
        CHECK(t.cities[winner].credit==surplus && t.cities[1-winner].credit==5);
        CHECK(t.cities[1-winner].paid==0 && t.gains[2]==1);
        CHECK(g->players[1-winner].borders[mid].owner==-1);
        // A closed border must not consume credit.
        t.expand(w,g->players,2,[](int){return 5;});
        CHECK(t.gains[2]==1 && t.cities[1-winner].credit==10);
    }
}

void border_capture() {
    auto g=std::make_unique<Game>(700);
    g->enable_borders(3);
    auto& t=g->conflict.territory;
    auto& a=g->players[0];
    auto& b=g->players[1];
    for(int i=1;i<=4;++i)
        t.expand(g->world,g->players,i,[](int){return 20;});
    int center=a.home, distant=a.owned.back();
    CHECK(a.borders[distant].ring==2);
    int count=int(a.owned.size());
    int other=tile(0,10);
    g->world.tiles[other]={Plain,Town,0};
    a.cities.push_back(other);
    t.found(g->world,a,other);
    int keep=a.owned.back();
    a.resorts.set(distant);
    a.improved.set(a.owned[1]).set(keep);
    a.improvements=2;
    a.builder=a.owned[2];
    a.work_left=2;
    a.building_resort=true;
    g->conflict.transfer(g->world,center,a,b,7);
    CHECK(t.captures==1 && t.transferred==count && t.owner(g->world,distant)==1);
    CHECK(t.owner(g->world,keep)==0 && a.improvements==1 && a.improved[keep]);
    CHECK(!a.resorts.any() && !b.resorts.any() && !a.building_resort && !a.work_left && a.builder==-1);
    CHECK(a.borders[distant].ring==-1 && a.borders[distant].owner==1);
    CHECK(b.borders[distant].ring==2 && t.cities[0].paid==4);
    g->conflict.transfer(g->world,other,a,b,8);
    CHECK(a.owned.empty() && a.eliminated && !a.improved.any());
}

void border_fog() {
    auto game=std::make_unique<Game>(46);
    game->enable_borders(3);
    auto& v=game->players[0];
    auto& t=game->conflict.territory;
    int p=game->players[1].owned.back();
    v.scout=p;
    game->observe(v);
    CHECK(v.visible[p] && v.borders[p].owner==1 && v.borders[p].ring==-1);
    v.scout=v.home;
    game->observe(v);
    CHECK(!v.visible[p]);
    auto old=v;
    game->conflict.transfer(game->world,game->players[1].home,game->players[1],game->players[2],1);
    game->world.tiles[p].land=Ridge;
    game->observe(v);
    CHECK(t.owner(game->world,p)==2 && v==old);
    CHECK(decide(v,Policy::Adaptive)==decide(old,Policy::Adaptive));
    CHECK(choose_resort(v,{})==choose_resort(old,{}));
    v.scout=p;
    game->observe(v);
    CHECK(v.visible[p] && v.borders[p].owner==2 && v.memory[p].land==Ridge);
}

void border_settlement() {
    auto base=std::make_unique<Game>(31);
    auto& g=*base;
    // Two cities approach the same patch from opposite sides. The settler
    // already explored it and left before the other border advanced.
    int a=tile(10,20), b=a+8, patch=a+5;
    for(auto& v:g.players) v=Player{};
    g.world.tiles.fill({Plain});
    for(int i=0;i<majors;++i) {
        auto& v=g.players[i];
        v.id=i;
        int c=i>=2?tile(40+i*5,10):(i?b:a);
        g.world.tiles[c]={Plain,Capital,i};
        v.cities={c};
        v.home=v.scout=c;
    }
    g.enable_borders(3);
    auto& v=g.players[0];
    v.scout=patch;
    g.observe(v);
    v.scout=a;
    g.observe(v);
    CHECK(!v.visible[patch] && v.known[patch] && site_score(v,patch)>0);
    auto claimed=std::make_unique<Game>(g);
    auto& rival=claimed->players[1];
    auto& t=claimed->conflict.territory;
    t.claim(t.cities[1],rival,patch+1);
    t.claim(t.cities[1],rival,patch);
    auto& other=claimed->players[0];
    claimed->observe(other);
    CHECK(v==other && site_score(v,patch)==site_score(other,patch));
    v.settler.pos=other.settler.pos=patch;
    g.advance_settler(v);
    claimed->advance_settler(other);
    CHECK(v.cities.back()==patch && g.conflict.territory.parent[patch]==patch);
    CHECK(other.failed_sites==1 && t.owner(claimed->world,patch)==1);
    CHECK(other.unclaimed(patch)); // collision does not reveal the hidden owner
}

void border_sites() {
    auto g=std::make_unique<Game>(95);
    g->coast_mode=CoastMode::BuiltAppeal;
    auto& v=g->players[0];
    v=Player{};
    int center=tile(10,10), p=center+3;
    v.cities={center};
    v.known.set(p);
    v.memory[p]={Plain};
    for(int q:geometry.adjacent[p]) v.known.set(q);
    v.borders.resize(cells);
    v.knowledge=resort_science;
    v.supply=builder_cost;
    v.resort_radius=3;
    CHECK(!vacant_beach(v,p) && choose_resort(v,{})==-1);
    Territory::publish(v,center,p);
    v.resort_radius=2;
    CHECK(!vacant_beach(v,p) && choose_resort(v,{})==-1);
    g->advance_builder(v,p,true);
    CHECK(v.builder==-1 && v.supply==builder_cost);
    BorderLog alt;
    auto before=v;
    alt.before(*g);
    CHECK(v==before && !alt.ready[0][1] && alt.ready[0][2]==1);
    v.resort_radius=3;
    CHECK(vacant_beach(v,p) && choose_resort(v,{})==p);
    g->advance_builder(v,p); // ordinary improvements still require one ring
    CHECK(v.builder==-1);
    g->advance_builder(v,p,true);
    CHECK(v.builder==p && v.supply==0);
    g->advance_builder(v,-1);
    g->advance_builder(v,-1);
    CHECK(v.resorts[p]);
}

void border_invariants() {
    for(int mode=0;mode<=3;++mode) {
        auto g=std::make_unique<Game>(1234);
        g->enable_borders(mode);
        auto& t=g->conflict.territory;
        for(int k=1;k<=100;++k)
            t.expand(g->world,g->players,k,[](int){return 2000;});
        for(auto& v:g->players) {
            g->observe(v);
            for(int p:v.owned) {
                CHECK(v.known[p] && v.visible[p] && t.owner(g->world,p)==v.id);
                CHECK(distance(t.parent[p],p)<=(mode?5:1));
            }
        }
        CHECK((t.gains[5]>0)==bool(mode));
    }
}

void resort_clock_events() {
    auto match=std::make_unique<Campaign>(200,Focus::Science,true);
    Game& g=match->game;
    auto& v=g.players[0];
    v=Player{};
    int c=tile(10,10), p=c+1;
    v.cities={c};
    v.memory[c]={Plain,Capital,0};
    v.memory[p]={Plain};
    v.known.set(c).set(p);
    ResortClock log;
    auto& r=log.records[0];
    log.before(g);
    CHECK(!r.land); // unseen tiles that default to Sea cannot create a site
    for(int q:geometry.adjacent[p]) v.known.set(q);
    g.round=1;
    log.before(g);
    CHECK(r.land==2 && !r.ready);
    v.improved.set(p);
    v.knowledge=resort_science;
    g.round=2;
    log.after(*match);
    log.before(g);
    CHECK(r.radio==2 && r.shore==3 && r.flat==3 && r.appeal==3 && !r.ready); // site was taken before unlock
    int other=tile(40,40);
    v.cities.push_back(other);
    v.memory[other]={Plain,Town,0};
    v.memory[other+1]={Plain};
    v.known.set(other+1);
    for(int q:geometry.adjacent[other+1]) v.known.set(q);
    log.before(g);
    CHECK(r.ready==3 && r.land==2);
    g.round=3;
    v.resort_starts=1;
    g.conflict.industry[c].project=Project::Launch;
    log.after(*match);
    CHECK(r.start==3 && r.project==3 && !r.launch);
    g.round=5;
    v.resort_completions=2;
    match->tourism.sources[0].coast=9;
    log.after(*match);
    CHECK(r.built==5 && r.output==5 && r.producing==1);
    g.round=6;
    match->tourism.sources[0].coast=0;
    v.launches=1;
    log.after(*match);
    CHECK(r.project==3 && r.launch==6 && r.producing==1);
    g.round=v.eliminated=7;
    log.after(*match);
    CHECK(r.lost==7 && r.producing==1 && r.built==5);
}

void resort_clock_passive() {
    auto a=std::make_unique<Campaign>(5750000,Focus::Science,true,0,Rules{.tourism=TourismMode::Normal});
    a->game.coast_mode=CoastMode::BuiltAppeal;
    auto b=std::make_unique<Campaign>(*a);
    ResortClock log;
    for(int turn=1;turn<=200;++turn) {
        log.before(a->game);
        auto x=a->step(200), y=b->step(200);
        log.after(*a);
        CHECK(x==y && a->game.players==b->game.players);
        CHECK(a->game.conflict.industry==b->game.conflict.industry);
        CHECK(a->tourism.sources==b->tourism.sources && a->tourism.pressure==b->tourism.pressure);
        if(x.reason!=Finish::Running) break;
    }
}

void resort_sites() {
    Player v;
    const int p=tile(0,10);
    const auto& ring=geometry.adjacent[p];
    v.memory[p].land=Plain;
    v.known.set(p);
    for(int q:ring) {
        v.known.set(q);
        v.memory[q].land=Plain;
    }
    for(int i=0;i<4;i++) v.memory[ring[i]].land=Grove;
    CHECK(!beach(v,p).eligible()); // inland forest
    v.memory[ring[3]].land=Sea; // across the map seam
    CHECK(beach(v,p).eligible() && beach(v,p).appeal==4);
    v.known.reset(ring[0]);
    CHECK(!beach(v,p).eligible());
    auto other=v;
    other.memory[ring[0]]={Sea,Camp};
    CHECK(beach(v,p).appeal==beach(other,p).appeal);
    v.known.set(ring[0]);
    v.memory[ring[4]].land=Ridge;
    v.improved.set(ring[4]);
    CHECK(beach(v,p).appeal==3);
    v.improved.reset(ring[4]);
    v.memory[ring[4]].feature=Camp;
    CHECK(beach(v,p).appeal==3);
    v.memory[ring[4]]={Sea};
    v.knowledge=resort_science;
    v.improved.set(p);
    v.discovered={p};
    int count=0;
    CHECK(resort_tourism(v,CoastMode::Threshold,count)==4);
    CHECK(resort_tourism(v,CoastMode::Appeal,count)==5);
    CHECK(resort_tourism(v,CoastMode::BuiltAppeal,count)==0 && count==2);
    v.memory[p].land=Ridge;
    CHECK(!beach(v,p).eligible());
    v.memory[p]={Plain,Town};
    CHECK(!beach(v,p).eligible());
}

void resort_builder() {
    auto game=std::make_unique<Game>(100);
    auto& g=*game;
    g.coast_mode=CoastMode::BuiltAppeal;
    auto& v=g.players[0];
    v=Player{};
    int city=tile(20,20), p=tile(21,20), better=tile(19,20);
    v.scout=city;
    v.cities={city};
    v.discovered=geometry.sight[city];
    for(int q:v.discovered) v.known.set(q); // default sea
    v.memory[city]={Plain,Capital,0};
    v.memory[p]=v.memory[better]={Plain};
    v.memory[tile(22,20)]={Plain};
    CHECK(beach(v,p).appeal==4 && beach(v,better).appeal==5);
    v.supply=builder_cost;
    v.knowledge=resort_science-1;
    CHECK(choose_resort(v,{})==-1);
    v.knowledge++;
    CHECK(choose_resort(v,{})==better);
    CHECK(choose_resort(v,Action{.work=p})==-1);
    v.supply--;
    CHECK(choose_resort(v,{})==-1);
    v.supply++;
    g.execute(v,{});
    CHECK(v.supply==0 && v.builder==better && v.building_resort && v.resort_starts==1);
    g.execute(v,{});
    CHECK(!v.resorts.any());
    g.execute(v,{});
    CHECK(v.resorts[better] && !v.improved[better] && !v.improvements && v.resort_completions==1);
    int count=0;
    CHECK(resort_tourism(v,g.coast_mode,count)==5 && count==1);
    v.supply=builder_cost;
    g.advance_builder(v,better);
    CHECK(v.builder==-1 && v.supply==builder_cost);
    g.execute(v,{});
    CHECK(v.builder==p);
    v.cities.push_back(tile(40,40));
    g.conflict.transfer(g.world,city,v,g.players[1],1);
    CHECK(!v.resorts.any() && v.builder==-1 && !v.building_resort);
    CHECK(v.resort_starts==2 && v.resort_completions==1);
}

void tourism_scales() {
    for(int k=0;k<4;++k) {
        Tourism t;
        t.unscaled_home=k&1;
        t.unscaled_away=k&2;
        t.alive.set(0).set(1).set(2);
        t.met[0].set(1).set(2);
        Tourism::Counts culture{100,200,200};
        t.sources[0].writing=(k&2?1600:800)-1;
        t.resolve(culture,TourismMode::Normal);
        CHECK(t.foreign[0]==0 && t.domestic[0]==(k&1?1:2));
        t.sources[0].writing=1;
        t.resolve(culture,TourismMode::Normal);
        CHECK(t.foreign[0]==2 && t.target[0]==(k&1?2:4));
        CHECK(t.won(0)==bool(k&1));
    }
}

void tourist_race() {
    Tourism t;
    t.alive.set(0).set(1).set(2);
    Tourism::Counts culture{50000,150,100};
    t.met[0].set(1).set(2);
    t.sources[0].writing=799;
    t.resolve(culture,TourismMode::Normal);
    CHECK(!t.won(0) && t.foreign[0]==0 && t.domestic[0]==1000);
    t.sources[0].writing=1;
    t.resolve(culture,TourismMode::Normal);
    CHECK(t.foreign[0]==2 && t.domestic[1]==2 && t.domestic[2]==1);
    CHECK(t.target[0]==3 && !t.won(0)); // exact tie with the largest rival
    t.sources[0].writing=800;
    t.resolve(culture,TourismMode::Normal);
    CHECK(t.foreign[0]==4 && t.target[0]==2 && t.won(0));
    t.alive.reset(1);
    t.resolve(culture,TourismMode::Normal);
    CHECK(t.foreign[0]==3 && t.pressure[0][1]==1600 && t.target[0]==1);
    t.alive.reset(2);
    t.resolve(culture,TourismMode::Normal);
    CHECK(!t.won(0) && !t.won(1));
}

void tourist_visibility() {
    Tourism t;
    Player v;
    v.discovered={12};
    v.memory[12].owner=2;
    t.discover(v);
    CHECK(t.met[0].none());
    v.visible.set(12);
    v.rivals.push_back({13,1,5});
    t.discover(v);
    CHECK(t.met[0].count()==2 && t.met[1][0] && t.met[2][0]);
    v.visible.reset();
    v.rivals.clear();
    t.discover(v);
    t.alive.set();
    t.sources[0].writing=1600;
    t.resolve({},TourismMode::MuteHome);
    CHECK(!t.won(0) && t.pressure[0][1]==0);
    t.resolve({},TourismMode::Normal);
    CHECK(!t.pressure[0][0] && !t.pressure[0][3] && t.foreign[0]==4);
    // Unmet civilizations still defend the global victory threshold.
    Tourism::Counts culture{};
    culture[7]=5000;
    t.resolve(culture,TourismMode::Normal);
    CHECK(t.target[0]==101 && !t.won(0));
}

void tourist_sources() {
    City c;
    c.theatre=c.museum=true;
    Attractions a;
    for(int i=0;i<15;++i) collect(c,899,a);
    CHECK(a.total()==0);
    collect(c,899,a);
    CHECK(a.writing==2 && c.dig_age==0);
    for(int i=0;i<40;++i) {
        a={};
        collect(c,900,a);
    }
    CHECK(a.writing==8 && a.artifacts==9);
    Player v;
    v.knowledge=3200;
    v.discovered={12};
    v.improved.set(12);
    v.memory[12].land=Plain;
    CHECK(!coastal_tourism(v));
    v.known.set(13);
    CHECK(coastal_tourism(v)==4);
    v.improved.reset();
    CHECK(!coastal_tourism(v));
    v.culture=99999;
    CHECK(choose_project(v,c,Focus::Culture,Rules{.tourism=TourismMode::Normal})!=Project::Festival);
}

void tourism_control() {
    auto a=std::make_unique<Campaign>(2100000,Focus::Culture,true,0,Rules{.tourism=TourismMode::Normal});
    auto z=std::make_unique<Campaign>(2100000,Focus::Culture,true,0,Rules{.tourism=TourismMode::MuteHome});
    for(int i=0;i<200;++i) {
        auto t=a->step(200), u=z->step(200);
        CHECK(a->game.players==z->game.players && a->game.conflict.industry==z->game.conflict.industry);
        CHECK(a->tourism.sources==z->tourism.sources && !z->tourism.foreign[0]);
        for(const auto& v:a->game.players) CHECK(!v.festivals);
        if(t.reason!=Finish::Running || u.reason!=Finish::Running) break;
    }
    // A complete production and adjudication turn, one visitor below the threshold.
    auto race=std::make_unique<Campaign>(1,Focus::Culture,true,0,Rules{.tourism=TourismMode::Normal});
    auto& c=race->game.conflict.industry[race->game.players[0].home];
    c.theatre=true;
    c.writing_age=15;
    race->tourism.met[0].set(1);
    race->tourism.met[1].set(0);
    race->tourism.pressure[0][1]=798;
    auto victory=race->step(200);
    CHECK(victory.reason==Finish::Culture && victory.winner==0 && race->tourism.foreign[0]==1);
    Game g(1);
    g.players[0].festivals=8;
    Tourism t;
    CHECK(adjudicate(g,200,false,&t).reason==Finish::Running);
    t.alive.set();
    t.target.fill(2);
    t.foreign[0]=2;
    CHECK(adjudicate(g,200,false,&t).reason==Finish::Culture);
    t.foreign[1]=3;
    CHECK(adjudicate(g,200,false,&t).reason==Finish::Draw);
}

void culture_milestones() {
    Campaign sim(12,Focus::Culture,true,0);
    auto& g=sim.game;
    auto& v=g.players[0];
    auto& city=g.conflict.industry[v.home];
    CultureLog log;
    CHECK(sim.rules.culture_required()==2500 && final_projects==8);
    v.culture=2500;
    g.round=95;
    log.sample(sim);
    CHECK(log.goal==95 && !log.start && !log.first);
    city.project=Project::Festival;
    ++g.round;
    log.sample(sim);
    CHECK(log.start==96 && log.active==1 && !log.first);
    city.project=Project::Idle;
    ++g.round;
    v.festivals=2;
    log.sample(sim);
    CHECK(!log.active && log.first==97 && !log.fourth);
    v.festivals=6;
    ++g.round;
    log.sample(sim);
    CHECK(log.fourth==98 && !log.seventh);
    v.festivals=9;
    ++g.round;
    log.sample(sim);
    CHECK(log.first==97 && log.seventh==99 && log.eighth==99);
    CultureLog instant;
    instant.sample(sim);
    CHECK(instant.start==99 && instant.first==99);
    v.eliminated=100;
    ++g.round;
    log.sample(sim);
    CHECK(log.history[3].cities==0 && log.goal==95 && log.eighth==99);
}

void culture_passive() {
    auto a=std::make_unique<Campaign>(2100000,Focus::Culture,true,0);
    auto b=std::make_unique<Campaign>(2100000,Focus::Culture,true,0);
    CultureLog log;
    Result result;
    do {
        result=a->step(200);
        log.sample(*a);
        CHECK(result==b->step(200));
        CHECK(a->game.players==b->game.players);
        CHECK(a->game.conflict.industry==b->game.conflict.industry);
        const auto& v=a->game.players[0];
        CHECK(log.people+log.base<=v.culture);
        CHECK((v.culture-log.people-log.base)%4==0);
    } while(result.reason==Finish::Running);
    CHECK(log.history[0].cities && log.history[1].cities);
    CHECK(log.history[1].culture>=log.history[0].culture);
}

void industry_and_capture() {
    Campaign sim(12,Focus::Science,true);
    auto& g=sim.game;
    auto& a=g.players[0];
    auto& b=g.players[1];
    auto& c=g.conflict.industry[b.home];
    auto& capital=g.conflict.industry[a.home];
    produce(a,capital,a.home,Focus::Science);
    produce(b,c,b.home,Focus::Culture);
    CHECK(capital.project==Project::Lab && c.project==Project::Theatre);
    auto old=capital;
    for(int i=0;i<20;i++) produce(b,c,b.home,Focus::Culture);
    CHECK(c.theatre && c.work>0 && capital==old);
    g.conflict.transfer(g.world,b.home,b,a,1);
    CHECK(c.theatre && !c.work && c.project==Project::Idle);
    CHECK(choose_project(a,c,Focus::Science)==Project::Lab);
    c.lab=true;
    a.era=3;
    a.gold=24;
    c.work=70;
    produce(a,c,b.home,Focus::Science);
    CHECK(a.launches==1 && c.project==Project::Idle && a.gold==25);
    a.culture=2500;
    CHECK(choose_project(a,c,Focus::Culture)==Project::Festival);
}

void campaign_visibility() {
    Campaign sim(43,Focus::Science,true);
    auto& g=sim.game;
    auto& v=g.players[0];
    auto& enemy=g.players[1];
    int p=enemy.home;
    v.scout=p;
    g.observe(v);
    v.scout=v.home;
    g.observe(v);
    CHECK(v.known[p] && !v.visible[p]);
    auto before=v;
    sim.game.conflict.industry[p].project=Project::Launch;
    enemy.launches=7;
    enemy.gold=200;
    sim.observe_projects(v);
    CHECK(before==v && plan_war(before,Policy::Adaptive)==plan_war(v,Policy::Adaptive));
    v.scout=p;
    g.observe(v);
    sim.observe_projects(v);
    CHECK(v.seen_final_project[1]);
    v.scout=v.home;
    g.observe(v);
    sim.game.conflict.industry[p].project=Project::Idle;
    sim.observe_projects(v);
    CHECK(v.seen_final_project[1]);
    v.gold=30;
    v.era=3;
    City lab;
    lab.lab=true;
    City other=lab;
    before=v;
    before.seen_final_project.reset();
    produce(v,lab,v.home,Focus::Science);
    produce(before,other,v.home,Focus::Science);
    CHECK(lab.work==other.work+2);
}

void technology_and_diplomacy() {
    Game g(12);
    auto& a=g.players[0];
    auto& b=g.players[1];
    CHECK(technology(179)==0 && technology(180)==1 && technology(900)==2 && technology(3200)==3);
    a.supply=3*muster_cost;
    for(int i=0;i<3;i++) {
        a.era=i;
        Conflict::muster(a,a.home);
        CHECK(a.troops[i].kind==Unit(i));
    }
    Conflict::declare(a,b,1);
    b.supply=100;
    negotiate(a,b,13);
    CHECK(a.wars[b.id] && b.wars[a.id]);
    b.supply=0;
    negotiate(a,b,14);
    CHECK(!a.wars[b.id] && !b.wars[a.id] && a.treaties==1 && b.treaties==1);
    Conflict::declare(b,a,23);
    CHECK(!a.wars[b.id] && !b.wars[a.id]);
    Conflict::declare(b,a,24);
    CHECK(a.wars[b.id] && b.wars[a.id] && a.war_start[b.id]==24);
    a.supply=b.supply=100;
    negotiate(a,b,48);
    CHECK(a.treaties==2 && !a.wars[b.id]);
}

void campaign_endings() {
    Game g(111);
    g.round=200;
    CHECK(adjudicate(g,200).reason==Finish::Timeout);
    auto& a=g.players[0];
    a.launches=final_projects;
    CHECK((adjudicate(g,200)==Result{Finish::Science,0,true}));
    g.players[2].festivals=final_projects;
    CHECK((adjudicate(g,200)==Result{Finish::Draw,-1,true}));
    a.eliminated=100;
    CHECK((adjudicate(g,200)==Result{Finish::Culture,2,false}));
    g.players[1].launches=final_projects;
    CHECK((adjudicate(g,200)==Result{Finish::Draw,-1,false}));
    Game h(55);
    auto& v=h.players[0];
    for(auto& rival:h.players) if(rival.id && (rival.home%width<width/2)==(v.home%width<width/2))
        h.conflict.transfer(h.world,rival.home,rival,v,1);
    CHECK((adjudicate(h,200)==Result{Finish::Region,0,true}));
}

void rotation_and_audit() {
    Game original(390), rotated(390,true,30,true,4);
    for(int p=0;p<cells;p++) {
        auto a=original.world.tiles[p], b=rotated.world.tiles[p];
        CHECK(a.feature==b.feature && a.land==b.land);
        if(a.feature==Capital) CHECK(b.owner==(a.owner+4)%majors);
    }
    for(auto& v:rotated.players) {
        CHECK(v.home==original.world.starts[(v.id+4)%majors]);
        CHECK(v.memory[v.home].owner==v.id);
    }
    auto& a=original.players[0];
    CapitalAudit audit;
    for(auto& v:original.players) {
        a.scout=v.home;
        original.observe(a);
    }
    CHECK(CapitalAudit::known_capitals(a)==4);
    for(auto& v:original.players) {
        if(v.id && v.home%width/(width/2)==a.home%width/(width/2)) {
            original.conflict.transfer(original.world,v.home,v,a,2);
            audit.sample(original);
            CHECK(audit.ready[0]==(a.cities.size()>=3));
        }
    }
    CHECK(audit.peak[0]==4 && adjudicate(original,250,true).reason==Finish::Region);
}

void study_fog() {
    Game g(43);
    auto& a=g.players[0];
    int direction=explore_frontier(a);
    CHECK(direction>=0 && direction<6);
    int next=geometry.adjacent[a.scout][direction];
    CHECK(next>=0 && a.known[next] && a.memory[next].land!=Sea);
    Player old=a;
    int hidden=g.players[1].home;
    CHECK(!a.known[hidden]);
    g.world.tiles[hidden]={Plain,Empty,-1};
    g.players[1].troops[0]={hidden,7,0,Unit::Shield};
    g.observe(a);
    CHECK(old==a && direction==explore_frontier(a));
    CHECK(plan_war(old,Policy::Adaptive,true)==plan_war(a,Policy::Adaptive,true));
    int town=tile(a.home%width+4,a.home/width);
    int city=tile(a.home%width+20,a.home/width);
    a.memory[town]={Plain,Town,1};
    a.memory[city]={Plain,Capital,2};
    a.known.set(town); a.known.set(city);
    a.discovered.push_back(town); a.discovered.push_back(city);
    a.troops[0]={a.home,5,0};
    CHECK(plan_war(a,Policy::Adaptive).declare_on==1);
    CHECK(plan_war(a,Policy::Adaptive,true).declare_on==2);
    a.truce_until[2]=10;
    CHECK(plan_war(a,Policy::Adaptive,true).declare_on==1);
}

void study_controls() {
    Game g(11);
    auto& a=g.players[0];
    a.knowledge=3999;
    a.era=3;
    a.culture=3124;
    City city;
    city.lab=city.theatre=city.market=true;
    CHECK(choose_project(a,city,Focus::Science,Rules{.unlock_pct=125})==Project::Idle);
    CHECK(choose_project(a,city,Focus::Culture,Rules{.unlock_pct=125})==Project::Idle);
    a.knowledge++; a.culture++;
    CHECK(choose_project(a,city,Focus::Science,Rules{.unlock_pct=125})==Project::Launch);
    CHECK(choose_project(a,city,Focus::Culture,Rules{.unlock_pct=125})==Project::Festival);
    a.seen_final_project.set(1);
    a.respond=false;
    a.gold=24;
    city.work=70;
    Rules rules;
    rules.project_cost=108;
    produce(a,city,a.home,Focus::Science,rules);
    CHECK(!a.launches && city.work==77+(a.memory[a.home].land==Ridge));
    CHECK(!a.alerted(1) && a.seen_final_project[1]);
    a.launches=final_projects;
    CHECK(adjudicate(g,250,true).reason==Finish::Running);
    CHECK(adjudicate(g,250).reason==Finish::Science);
    g.round=250;
    CHECK(adjudicate(g,250,true).reason==Finish::Timeout);
}

// In these matched games only the terminal condition changes. Keep the
// late regional victories reproducible without feeding their seeds to a policy.
void late_regional_wins() {
    struct Case {
        int seed, normal_end, normal_winner, regional_winner, discover, third, finish;
    };
    constexpr Case cases[]={
        {301406,129,6,6,150,155,185},
        {301568,122,1,1,127,140,158},
        {302225,124,7,4,166,209,233},
        {302923,123,3,7,196,206,220},
    };
    for(auto sample:cases) {
        Rules rules;
        rules.explore=rules.capitals=sample.seed!=301406;
        Campaign normal(sample.seed,Focus::Science,true,30,rules);
        rules.region_only=true;
        Campaign extended(sample.seed,Focus::Science,true,30,rules);
        int discover=0,third=0;
        for(int turn=1;turn<=sample.finish;turn++) {
            auto r=extended.step(250);
            const auto& v=extended.game.players[sample.regional_winner];
            if(!discover && CapitalAudit::known_capitals(v)==4) discover=turn;
            if(!third && held_capitals(v)>=3) third=turn;
            if(turn<=sample.normal_end) {
                auto base=normal.step(200);
                CHECK(normal.game.players==extended.game.players);
                CHECK(normal.game.world.tiles==extended.game.world.tiles);
                CHECK(normal.game.conflict.industry==extended.game.conflict.industry);
                if(turn==sample.normal_end) CHECK(base.winner==sample.normal_winner);
                else CHECK(base.reason==Finish::Running);
            }
            if(turn==sample.finish)
                CHECK(r.reason==Finish::Region && r.winner==sample.regional_winner);
            else CHECK(r.reason==Finish::Running);
        }
        CHECK(discover==sample.discover && third==sample.third);
    }
}

Player front_line() {
    Player v;
    v.home=v.scout=tile(10,10);
    v.cities={v.home};
    v.supply=50;
    for(int p=v.home;p<=v.home+5;p++) {
        v.known.set(p);
        v.visible.set(p);
        v.discovered.push_back(p);
        v.memory[p]={Plain,Empty,-1};
    }
    v.memory[v.home]={Plain,Capital,0};
    v.memory[v.home+5]={Plain,Capital,1};
    v.troops[0]={v.home,5,0};
    return v;
}

void field_actions() {
    auto v=front_line();
    auto order=[&](Doctrine d){return field_orders(v,Policy::Adaptive,d);};
    CHECK(order(Doctrine::Baseline).muster_at==v.home);
    CHECK(order(Doctrine::Budget).reserving && order(Doctrine::Budget).muster_at==-1);
    CHECK(order(Doctrine::Develop).declare_on==-1);
    CHECK(order(Doctrine::Group).grouping && order(Doctrine::Group).declare_on==-1);
    v.supply=70;
    CHECK(order(Doctrine::Budget).muster_at==v.home);
    v.troops[1]={v.home+1,6,0};
    auto push=order(Doctrine::Group);
    CHECK(push.declare_on==1 && push.moves[1].destination==v.home+2);
    v.troops[1].pos=v.home+4;
    v.troops[0].pos=v.home+3;
    CHECK(order(Doctrine::Group).moves[1].attack_owner==1);
    v.troops[1].hp=2;
    auto retreat=order(Doctrine::Group);
    CHECK(retreat.retreating && retreat.moves[1].destination==v.home+3);
    v.wars.set(1);
    v.rivals.push_back({v.home+1,1,6});
    v.supply=50;
    CHECK(order(Doctrine::Reserve).muster_at==v.home);
    CHECK(order(Doctrine::Hold).danger==v.home+1);
    CHECK(!order(Doctrine::Budget).reserving);
}

void field_occupation() {
    Rules rules;
    rules.doctrine=Doctrine::Hold;
    Campaign c(1,Focus::Science,true,30,rules);
    auto& g=c.game;
    auto& a=g.players[0];
    auto& b=g.players[1];
    int p=b.home;
    b.cities.push_back(p+1);
    b.population=2;
    FieldLog log;
    log.target=p;
    log.selected=1;
    log.assault(p,2);
    g.conflict.transfer(g.world,p,b,a,2,&log);
    a.troops[0]={p,5,0};
    a.round=6;
    CHECK(field_orders(a,Policy::Adaptive,Doctrine::Hold).holding);
    a.round=7;
    CHECK(!field_orders(a,Policy::Adaptive,Doctrine::Hold).holding);
    g.conflict.transfer(g.world,p,a,b,8,&log);
    CHECK(!a.occupied_until[p]);
    g.conflict.transfer(g.world,p,b,a,8,&log);
    CHECK(log.taken==2 && log.lost==8 && log.retaken==8);
    CHECK(log.recoveries==1 && log.reversals==1 && log.siege==2);
    CHECK(b.occupied_until.empty());
}

void field_visibility() {
    auto a=front_line();
    int goal=a.home+5;
    a.memory[goal-1]={Plain,Town,2};
    CHECK(dispatch(a,goal).pos==a.home && dispatch(a,goal,-1,true).pos<0);
    FieldLog log;
    log.decision(a,goal,1,false);
    CHECK(log.no_bypass==1 && log.route==1);
    a.known.reset(goal-1);
    std::erase(a.discovered,goal-1);
    a.visible.reset(goal-1);
    log.decision(a,goal,2,true);
    CHECK(log.disconnected==1 && log.diversions==1);
    auto b=a;
    b.memory[goal-1]={Sea,Empty,-1};
    for(auto doctrine:{Doctrine::Capitals,Doctrine::Group,Doctrine::Hold,
                       Doctrine::Reserve,Doctrine::Budget,Doctrine::Develop})
        CHECK(field_orders(a,Policy::Adaptive,doctrine)==field_orders(b,Policy::Adaptive,doctrine));
    CHECK(explore_frontier(a)==explore_frontier(b));
    a.troops[0].pos=goal-1;
    log.decision(a,-1,3,false);
    CHECK(log.adjacent==3 && log.target_turns==2);
}

void field_finance() {
    Game g(7);
    auto a=front_line();
    a.supply=1;
    Player b=a;
    b.id=1;
    Player rival=b;
    FieldLog log;
    g.first_upkeep=20;
    g.grow(a,&log);
    CHECK(a.supply==0 && log.paid==4);
    g.grow(b,&log);
    g.first_upkeep=0;
    g.grow(rival);
    CHECK(b==rival && log.paid==4);
    g.grow(a,&log);
    CHECK(a.supply==3 && log.paid==4);
}

void single_declaration() {
    auto v=front_line();
    Strategy p{5,4,19,2,2,0,Policy::Expansion};
    Declare first;
    first.once=true;
    first.policy.voters.fill({0,-1,true});
    DeclarationLog log;
    log.follow=true;
    auto issue=[&](int turn) {
        first.decide(v,p,Intervention::None,turn);
        auto order=p.orders(v);
        log.observe(v,p,Intervention::None,order,turn);
        return order.declare_on;
    };
    CHECK(issue(38)==-1 && !first.choice);
    for(int i=1;i<4;i++) v.cities.push_back(v.home+i);
    v.wars.set(3);
    v.truce_until[1]=100;
    CHECK(issue(39)==-1 && !first.choice);
    v.truce_until[1]=0;
    CHECK(issue(40)==1 && log.first_target==1 && log.wars==1 && log.sent_four==1);
    auto initial=first.view;
    v.wars.set(1);
    v.memory[v.home+4]={Plain,Capital,2};
    CHECK(issue(41)==-1 && p.declare_at==5 && v.wars.count()==2);
    CHECK(log.next_four==41 && log.next_wars==2 && log.next_target==2);
    CHECK(first.view==initial && !log.next_sent);
    v.cities.pop_back();
    CHECK(issue(42)==-1);
    v.cities.push_back(v.home+3);
    CHECK(issue(43)==-1 && log.sent_four==1);
    v.cities.push_back(v.home-1);
    CHECK(issue(44)==2 && log.next_sent==44 && log.next_four==41);
    CHECK(log.sent_four==1 && log.opportunity==40);
}

void repeat_observation() {
    auto v=front_line();
    for(int i=1;i<4;i++) v.cities.push_back(v.home+i);
    Strategy a{4,4,19,2,2,0,Policy::Expansion},b=a;
    b.declare_at=5;
    DeclarationLog x,y;
    x.follow=y.follow=true;
    for(int turn:{40,41,42}) {
        if(turn==41) {
            v.wars.set(1);
            v.memory[v.home+4]={Plain,Capital,2};
        }
        auto copy=v;
        x.observe(v,a,Intervention::None,a.orders(v),turn);
        y.observe(v,b,Intervention::None,b.orders(v),turn);
        CHECK(v==copy);
        if(turn==41) v.wars.set(2);
    }
    CHECK(x.first_target==1 && x.next_target==2 && x.next_four==41 && x.next_sent==41);
    CHECK(x.sent_four==2 && !y.sent_four && !y.next_sent);
    CHECK(x.next_target==y.next_target && x.next_four==y.next_four && x.next_wars==y.next_wars);
}

void declaration_choice() {
    auto v=front_line();
    Strategy p{5,4,19,2,2,0,Policy::Expansion};
    Declare d;
    d.policy.voters.fill({2,0,false}); // only declare at peace
    d.decide(v,p,Intervention::None,39);
    CHECK(!d.choice);
    for(int i=1;i<4;i++) v.cities.push_back(v.home+i);
    v.truce_until[1]=100;
    d.decide(v,p,Intervention::None,40);
    CHECK(!d.choice && p.declare_at==5);
    v.truce_until[1]=0;
    auto q=p;
    auto wait=d;
    d.decide(v,p,Intervention::None,41);
    CHECK(d.choice==4 && p.orders(v).declare_on==1 && d.view[4]==2);
    CHECK(d.view[1]==1 && d.view[11]==5 && d.view[10]==1);
    auto first=d.view;
    v.wars.set(2);
    wait.decide(v,q,Intervention::None,41);
    CHECK(wait.choice==5 && q.orders(v).declare_on<0 && wait.view[2]==1);
    d.decide(v,p,Intervention::None,42);
    CHECK(d.choice==4 && d.view==first && p.declare_at==4);
    v.wars.reset();
    wait.decide(v,q,Intervention::None,42);
    CHECK(wait.choice==5 && wait.view[0]==41 && wait.view[2]==1);
    v.cities.push_back(v.home+4);
    CHECK(q.orders(v).declare_on==1);
}

void declaration_visibility() {
    auto game=std::make_unique<Game>(2100000);
    auto& v=game->players[0];
    v=front_line();
    for(int i=1;i<4;i++) v.cities.push_back(v.home+i);
    int hidden=tile(35,30);
    CHECK(!v.known[hidden] && !v.visible[hidden]);
    Strategy a{5,4,19,2,2,0,Policy::Expansion},b=a;
    Declare x,y;
    x.policy.voters.fill({5,0,false});
    y.policy=x.policy;
    x.decide(v,a,Intervention::None,40);
    game->world.tiles[hidden].land=Ridge;
    game->players[1].troops[0]={hidden,5,0};
    game->players[1].supply+=500;
    v.memory[hidden]={Plain,Capital,1};
    y.decide(v,b,Intervention::None,40);
    CHECK(x.choice==4 && y.choice==4 && x.view==y.view);
    Declare visible;
    visible.policy=x.policy;
    v.rivals.push_back({v.home+4,1,5});
    visible.decide(v,b,Intervention::None,40);
    CHECK(visible.choice==5 && visible.view[6]==1);
}

void independent_thresholds() {
    auto v=front_line();
    v.supply=60;
    for(int i=1;i<4;i++) v.cities.push_back(v.home+i);
    for(int train:{4,5}) for(int declare:{4,5}) {
        Strategy plan{declare,train,19,2,2,0,Policy::Expansion};
        auto x=v;
        auto orders=plan.orders(x);
        CHECK((orders.muster_at>=0)==(train==4));
        CHECK((orders.declare_on>=0)==(declare==4));
        DeclarationLog log;
        log.observe(x,plan,Intervention::None,orders,43);
        CHECK(log.opportunity==43 && log.troops==1 && log.range==2 && log.wars==0);
        CHECK(log.first_towns==(declare==4?4:0));
        x.cities.push_back(x.home+4);
        orders=plan.orders(x);
        CHECK(orders.muster_at>=0 && orders.declare_on==1);
        log.observe(x,plan,Intervention::None,orders,44);
        CHECK(log.opportunity==43 && log.range==2 && log.first_towns==declare);
        x.cities.pop_back();
        x.wars.set(2);
        orders=plan.orders(x);
        CHECK(orders.muster_at>=0 && (orders.declare_on>=0)==(declare==4));
        DeclarationLog later;
        later.observe(x,plan,Intervention::None,orders,50);
        CHECK(later.wars==1);
        x.troops[0]={};
        DeclarationLog idle;
        idle.observe(x,plan,Intervention::None,plan.orders(x),51);
        CHECK(!idle.opportunity);
    }
}

void declaration_observation() {
    auto a=std::make_unique<Campaign>(3300001,Focus::Science,true,0);
    auto b=std::make_unique<Campaign>(3300001,Focus::Science,true,0);
    JointRun x(3,60,false),y(3,60,false);
    ExpansionRun priority;
    a->game.strategies[0]=b->game.strategies[0]=Strategy{4,4,19,2,2,0,Policy::Expansion};
    FieldLog log;
    DeclarationLog limits;
    log.declaration=&limits;
    for(int t=1;t<=50;++t) {
        for(auto* g:{&a->game,&b->game})
            priority.before(*g,{16,60,ExpansionMode::Fixed},{});
        a->step(200,&log,&x);
        b->step(200,nullptr,&y);
        CHECK(a->game.players==b->game.players);
    }
    CHECK(limits.opportunity==43 && limits.opening_army==1 && limits.first_towns==4);
    CHECK(limits.troops==1 && limits.wars==0);
}

void outbreak_commands() {
    std::array<Orders,majors> orders{};
    orders[0].declare_on=1;
    orders[1].declare_on=0;
    OutbreakLog log;
    // Neither command took effect. The second attempt opens just one war.
    log.record(40,0,0,orders);
    CHECK(!log.opening && log.failed_out50==1 && log.failed_in50==1);
    log.record(50,0,2,orders);
    CHECK(log.first_out==40 && log.first_in==40 && log.opening==50);
    CHECK(log.own==1 && log.incoming==1 && log.reciprocal==1 && log.opponents==1);
    CHECK(log.starts50==1 && log.mutual50==1 && !log.first_multi);
    orders={};
    orders[2].declare_on=0;
    log.record(51,2,6,orders);
    CHECK(log.first_multi==51 && log.opponents==1 && log.starts50==1 && log.received50==2);

    OutbreakLog multi;
    orders[0].declare_on=1;
    multi.record(20,0,6,orders);
    CHECK(multi.opponents==2 && !multi.reciprocal && multi.first_multi==20);
    CHECK(multi.own==1 && multi.incoming==1 && multi.starts50==2);
    OutbreakLog mixed;
    orders[1].declare_on=0;
    mixed.record(25,0,6,orders);
    CHECK(mixed.reciprocal==1 && mixed.opponents==2 && mixed.incoming==2);
    OutbreakLog blocked;
    mixed.record(26,6,6,orders);
    blocked.record(30,0,4,orders);
    CHECK(blocked.own==0 && blocked.incoming==1 && blocked.opponents==1);
    CHECK(blocked.failed_out50==1 && blocked.failed_in50==1);
}

void outbreak_passive() {
    auto a=std::make_unique<Campaign>(2100000,Focus::Science,true,0);
    auto b=std::make_unique<Campaign>(2100000,Focus::Science,true,0);
    FieldLog log;
    OutbreakLog events;
    log.outbreak=&events;
    for(int t=1;t<=80;t++) {
        a->step(200,&log);
        b->step(200);
        CHECK(a->game.players==b->game.players);
        CHECK(events.opening==a->game.players[0].first_war);
    }
    CHECK(events.opening>0);
}

void mobilize_once() {
    Strategy plan{4,4,19,2,2,0,Policy::Expansion};
    Mobilize m;
    m.policy.voters.fill({2,50,true});
    auto v=front_line();
    v.supply=51;
    auto decide=[&](){m.decide(v,plan,Intervention::Settle,42);};
    decide();
    CHECK(!m.choice);
    for(int i=1;i<4;++i) v.cities.push_back(v.home+i);
    v.wars.set(1);
    decide();
    CHECK(!m.choice);
    v.wars.reset();
    v.supply=50;
    decide();
    CHECK(!m.choice);
    v.supply=51;
    v.troops[1]={v.home,5,0};
    decide();
    CHECK(!m.choice);
    v.troops[1]={};
    v.truce_until[1]=10;
    decide();
    CHECK(!m.choice);
    v.truce_until[1]=0;
    decide();
    CHECK(m.choice==5 && plan.recruit_at==5 && plan.orders(v).muster_at<0);
    auto initial=m.view;
    v.supply=100;
    m.policy.voters.fill({0,-1,false});
    m.decide(v,plan,Intervention::None,43);
    CHECK(m.choice==5 && initial==m.view && plan.recruit_at==5);
    v.wars.set(1);
    CHECK(plan.orders(v).muster_at>=0);
}

void mobilize_visibility() {
    auto a=std::make_unique<Campaign>(2900015,Focus::Science,true,0);
    auto b=std::make_unique<Campaign>(2900015,Focus::Science,true,0);
    JointRun x(3,60,false), y(3,60,false);
    ExpansionRun priority;
    a->game.strategies[0]=b->game.strategies[0]=Strategy{4,4,19,2,2,0,Policy::Expansion};
    Mobilize now,wait;
    now.policy.voters.fill({0,-1,false});
    wait.policy.voters.fill({0,-1,true});
    for(int t=1;t<=40;t++) {
        for(auto* game:{&a->game,&b->game})
            priority.before(*game,{16,60,ExpansionMode::Fixed},{});
        a->step(200,nullptr,&x,&now);
        b->step(200,nullptr,&y,&wait);
        CHECK(!now.choice && !wait.choice && a->game.players==b->game.players);
    }
    auto& g=b->game;
    auto& v=g.players[0];
    int hidden=g.players[1].home;
    CHECK(!v.visible[hidden]);
    g.players[1].supply+=500;
    g.world.tiles[hidden].land=Ridge;
    Mobilize twin=now;
    auto plan=*g.strategies[0];
    twin.decide(v,plan,Intervention::Settle,41);
    a->step(200,nullptr,&x,&now);
    b->step(200,nullptr,&y,&wait);
    CHECK(twin.choice==now.choice && twin.view==now.view);
    CHECK(now.choice==4 && wait.choice==5 && now.view==wait.view);
    CHECK(now.view[0]==41 && now.view[2]==82);
}

void peacetime_training() {
    Strategy plan{4,4,19,2,2,0,Policy::Expansion};
    for(int towns=2;towns<=5;towns++) {
        auto v=front_line();
        v.supply=51;
        for(int i=1;i<towns;i++) v.cities.push_back(v.home+i);
        for(int minimum=3;minimum<=5;minimum++) {
            plan.recruit_at=minimum;
            auto o=plan.orders(v);
            CHECK((o.muster_at>=0)==(towns>=minimum));
            CHECK((o.declare_on>=0)==(towns>=4));
            v.wars.set(1);
            CHECK(plan.orders(v).muster_at>=0);
            v.wars.reset(1);
        }
        v.supply=50;
        CHECK(plan.orders(v).muster_at<0);
    }
    FieldLog log;
    log.record_muster(10,false,2);
    log.record_muster(30,true,4);
    log.record_muster(45,true,5);
    CHECK(log.first_muster==10 && log.first_peace_muster==30 && log.peace_towns==4);
    CHECK(log.muster_turns==3 && log.peace_count==2);
}

void combined_orders() {
    // A real example in the report. Recording the orders must not affect play.
    auto a=std::make_unique<Campaign>(2900015,Focus::Science,true,0);
    auto b=std::make_unique<Campaign>(2900015,Focus::Science,true,0);
    a->game.strategies[0]=b->game.strategies[0]=Strategy{4,4,19,2,2,0,Policy::Expansion};
    FieldLog log;
    JointRun x(3,60,false), y(3,60,false);
    ExpansionRun priority;
    for(int t=1;t<=41;t++) {
        for(auto* game:{&a->game,&b->game})
            priority.before(*game,{16,60,ExpansionMode::Fixed},{});
        if(t==41) CHECK(a->game.players[0].supply==82);
        a->step(200,&log,&x);
        b->step(200,nullptr,&y);
        CHECK(a->game.players==b->game.players);
    }
    CHECK(log.first_four==40 && log.first_peace_muster==41 && log.peace_towns==4);
    CHECK(log.combined_turn==41 && log.combined_supply==50);
    CHECK(a->game.players[0].builder>=0 && a->game.players[0].settler.pos>=0);
}

void strategy_controls() {
    auto v=front_line();
    Strategy p;
    CHECK(p.orders(v)==plan_war(v,Policy::Adaptive));
    p.declare_at=2;
    auto o=p.orders(v);
    CHECK(o.declare_on<0 && o.muster_at==v.home);
    p.recruit_at=2;
    CHECK(p.orders(v).muster_at<0);
    v.cities.push_back(v.home+1);
    CHECK(p.orders(v).declare_on==1 && p.orders(v).muster_at==v.home+1);
    p.army_limit=1;
    CHECK(p.orders(v).muster_at<0);
    v.wars.set(1);
    p.recruit_at=6;
    CHECK(p.orders(v).muster_at>=0);
    p.reserve=38;
    CHECK(p.orders(v).muster_at<0);
    v.rivals.push_back({v.home+4,1,5});
    CHECK(p.orders(v).muster_at>=0);
    p.defense_range=2;
    CHECK(p.orders(v).danger<0 && p.orders(v).muster_at<0);
    v.rivals[0].pos=v.home+2;
    CHECK(p.orders(v).danger>=0 && p.orders(v).muster_at>=0);
}

void strategy_observation() {
    Campaign a(42,Focus::Science,true), b(42,Focus::Science,true);
    Strategy s{4,4,38,2,2,50,Policy::Expansion};
    a.game.strategies[0]=b.game.strategies[0]=s;
    auto& x=a.game.players[0];
    auto& y=b.game.players[0];
    int remote=b.game.players[1].home;
    CHECK(!y.known[remote]);
    b.game.world.tiles[remote].land=Grove;
    b.game.players[1].troops[0]={remote,7,0,Unit::Shield};
    b.game.conflict.industry[remote].project=Project::Launch;
    b.game.observe(y);
    b.observe_projects(y);
    CHECK(x==y && s.orders(x)==s.orders(y));
    CHECK(decide(x,s.opening)==decide(y,s.opening));
    a.step(200);
    b.step(200);
    CHECK(a.game.conflict.industry[x.home]==b.game.conflict.industry[y.home]);
    CHECK(s.science_city(0) && !s.science_city(1));
    CHECK(!a.commitments[0]);
    x.culture=2500;
    a.step(200);
    CHECK(a.commitments[0]==Focus::Culture);
    x.knowledge=4000;
    x.era=3;
    a.step(200);
    CHECK(a.commitments[0]==Focus::Culture);
}

void strategy_baselines() {
    for(int pct:{0,100}) {
        Rules rules;
        rules.doctrine=Doctrine::Budget;
        Campaign old(1234,pct?Focus::Science:Focus::Culture,true,30,rules);
        Campaign current(1234,Focus::Science,true);
        current.game.strategies[0]=Strategy{1,1,38,3,138,pct};
        Result result;
        do {
            result=old.step(200);
            CHECK(current.step(200)==result);
            CHECK(current.game.players==old.game.players);
            CHECK(current.game.conflict.industry==old.game.conflict.industry);
        } while(result.reason==Finish::Running);
    }
}

void arena_policies() {
    Rules rules{.culture_pct=110};
    Campaign match(237,Focus::Science,true,0,rules);
    auto& game=match.game;
    for(int i=0;i<majors;++i) {
        // Opposite of the built-in alternating roles, plus two undecided seats.
        Strategy s;
        s.science_pct=i>=6?50:(i%2?0:100);
        game.strategies[i]=s;
    }
    game.players[6].culture=2500;
    game.players[7].culture=2750;
    match.step(200);
    for(int i=0;i<6;++i) {
        CHECK(match.commitments[i]==(i%2?Focus::Culture:Focus::Science));
        CHECK(game.conflict.industry[game.players[i].home].project==(i%2?Project::Theatre:Project::Lab));
    }
    CHECK(!match.commitments[6] && match.commitments[7]==Focus::Culture);
    auto& v=game.players[6];
    v.knowledge=3200;
    v.era=3;
    match.step(200);
    CHECK(match.commitments[6]==Focus::Science && match.commitments[7]==Focus::Culture);
    City city;
    city.theatre=true;
    for(int pct:{90,100,110}) {
        rules.culture_pct=pct;
        v.culture=25*pct-1;
        CHECK(choose_project(v,city,Focus::Culture,rules)!=Project::Festival);
        ++v.culture;
        CHECK(choose_project(v,city,Focus::Culture,rules)==Project::Festival);
    }
}

void arena_visibility() {
    Campaign a(31,Focus::Science,true), b(31,Focus::Science,true);
    Strategy s{4,4,19,2,2,0,Policy::Expansion};
    for(int i=0;i<majors;++i) a.game.strategies[i]=b.game.strategies[i]=s;
    int remote=b.game.players[0].home;
    b.game.world.tiles[remote].land=Ridge;
    b.game.players[0].troops[0]={remote,7,0,Unit::Shield};
    b.game.conflict.industry[remote].project=Project::Festival;
    for(int i=1;i<majors;++i) {
        auto& x=a.game.players[i];
        auto& y=b.game.players[i];
        CHECK(!y.known[remote]);
        b.game.observe(y);
        b.observe_projects(y);
        CHECK(x==y && s.orders(x)==s.orders(y));
        CHECK(decide(x,s.opening)==decide(y,s.opening));
    }
}

void choice_boundary() {
    Player v;
    v.population=10;
    v.cities={0,1};
    v.knowledge=3182;
    v.culture=2480;
    v.order=Inquiry;
    auto x=observe_choice(v,1,2,2500);
    CHECK(x[12]==2 && x[13]==2 && x[14]==0);
    ChoicePolicy policy;
    policy.voters.fill({14,0,true});
    CHECK(!policy.alternate(x));
    x[14]=1;
    CHECK(policy.alternate(x));
    policy.voters[0].above=false;
    CHECK(policy.alternate(x));
    policy.voters[1].above=false;
    CHECK(!policy.alternate(x));
    Campaign c(29,Focus::Culture,true);
    Decision d;
    d.apply(c,policy);
    CHECK(d.action==-1);
    for(int i=0;i<70;++i) CHECK(c.step(200).reason==Finish::Running);
    policy.voters.fill({0,-1,true});
    d.apply(c,policy);
    CHECK(d.action==1 && c.commitments[0]==Focus::Science);
    policy.voters.fill({0,-1,false});
    d.apply(c,policy);
    CHECK(d.action==1 && c.commitments[0]==Focus::Science);
    c.game.players[0].eliminated=70;
    Decision dead;
    dead.apply(c,policy);
    CHECK(dead.action==-1);
}

void choice_visibility() {
    Campaign c(463,Focus::Science,true);
    c.game.strategies[0]=Strategy{4,4,19,2,2,0,Policy::Expansion};
    for(int i=0;i<70;++i) CHECK(c.step(200).reason==Finish::Running);
    Campaign b=c;
    auto& y=b.game.players[0];
    int remote=-1;
    for(auto& p:b.game.players) {
        if(p.id && !p.eliminated && !y.known[p.home]) {remote=p.home; break;}
    }
    CHECK(remote>=0);
    b.game.world.tiles[remote].land=Ridge;
    b.game.conflict.industry[remote].lab=true;
    b.game.conflict.industry[remote].project=Project::Launch;
    b.game.players[1].knowledge+=4000;
    b.game.players[1].troops[0]={remote,10,0,Unit::Siege};
    // Preserve visible units, perturb only an unobserved position.
    if(c.game.players[1].troops[0].hp && y.visible[c.game.players[1].troops[0].pos])
        b.game.players[1].troops[0]=c.game.players[1].troops[0];
    b.game.observe(y);
    b.observe_projects(y);
    ChoicePolicy policy;
    policy.voters.fill({14,-5,true});
    Decision x,z;
    x.apply(c,policy);
    z.apply(b,policy);
    CHECK(x.action>=0 && x.x==z.x && x.action==z.action);
}

void timing_windows() {
    ChoicePolicy alternate;
    alternate.voters.fill({0,-1,true});
    Campaign a(471,Focus::Science,true);
    a.game.strategies[0]=Strategy{4,4,19,2,2,0,Policy::Expansion};
    Decision d;
    d.apply(a,alternate,0);
    CHECK(d.action==1 && a.commitments[0]==Focus::Science);
    a.step(200);
    CHECK(a.game.conflict.industry[a.game.players[0].home].project==Project::Lab);
    Campaign b(471,Focus::Science,true);
    b.game.strategies[0]=a.game.strategies[0];
    for(int i=0;i<10;++i) b.step(200);
    Decision scout;
    scout.apply(b,alternate,10,Intervention::Scout);
    CHECK(scout.action==1 && b.commitments[0]==Focus::Culture);
    for(int i=11;i<=31;++i) {
        b.step(200);
        CHECK(b.game.active_change(0)==(i<=30 ? Intervention::Scout:Intervention::None));
        for(int seat=1;seat<majors;++seat) CHECK(b.game.active_change(seat)==Intervention::None);
    }
    scout.apply(b,alternate,31,Intervention::Army);
    CHECK(b.game.active_change(0)==Intervention::None);
}

void timing_controls() {
    auto v=front_line();
    Strategy s{4,4,19,2,2,0,Policy::Expansion};
    v.supply=70;
    CHECK(s.orders(v).muster_at==-1);
    CHECK(s.orders(v,Intervention::Army).muster_at==v.home);
    CHECK(s.orders(v,Intervention::Army).declare_on==-1);
    v.warnings=1;
    CHECK(decide(v,s.opening,Intervention::Guard).recruit);
    CHECK(!decide(v,s.opening).recruit);
    v.warnings=0;
    CHECK(decide(v,s.opening,Intervention::Guard)==decide(v,s.opening));
    v.cities.push_back(v.home+1);
    CHECK(decide(v,s.opening).work>=0);
    CHECK(decide(v,s.opening,Intervention::Settle).work<0);
    v.settler.pos=v.home;
    CHECK(decide(v,s.opening,Intervention::Settle).work>=0);
    auto x=observe_choice(v,0,0,2500);
    CHECK(x[15]==6 && x[21]==1);
    v.memory[v.home+20]={Ridge,Camp,-1};
    CHECK(x==observe_choice(v,0,0,2500));
}

void expansion_visibility() {
    auto v=front_line();
    v.supply=47;
    auto x=expansion_view(v);
    CHECK(x[11]==1 && x[12]==site_score(v,v.home+4) && x[13]==1);
    CHECK(prioritize_settler(x));
    v.visible.reset(v.home+4); // Still remembered
    v.memory[v.home+6]={Ridge,Camp,-1}; // Unknown
    CHECK(x==expansion_view(v));
    v.blocked.set(v.home+4);
    CHECK(!prioritize_settler(expansion_view(v)));
    v.blocked.reset();
    v.memory[v.home+2].land=Sea;
    CHECK(expansion_view(v)[11]==0);
    v.memory[v.home+2].land=Plain;
    v.supply=48;
    CHECK(!prioritize_settler(expansion_view(v)));
    v.supply=47;
    v.warnings=1;
    CHECK(!prioritize_settler(expansion_view(v)));
    v.warnings=0;
    v.rivals.push_back({v.home+2,1,5});
    CHECK(prioritize_settler(expansion_view(v)));
    v.wars.set(1);
    CHECK(!prioritize_settler(expansion_view(v)));
}

void expansion_windows() {
    for(int stop:{50,60,70}) {
        Game g(123);
        ExpansionRun trial;
        std::array<ChoicePolicy,2> rules;
        rules[0].voters.fill({0,-1,stop>50});
        rules[1].voters.fill({0,-1,stop>60});
        for(int i=1;i<=75;++i) {
            trial.before(g,{16,60,ExpansionMode::Learned},rules);
            ++g.round;
            CHECK(g.active_change(0)==(i>=16 && i<=stop ? Intervention::Settle:Intervention::None));
            CHECK(g.active_change(1)==Intervention::None);
        }
        CHECK(trial.actions[0]==(stop>50));
        CHECK(trial.actions[1]==(stop==50?-1:int(stop==70)));
    }
    Game g(13);
    g.players[0]=front_line();
    ExpansionRun trial;
    for(int i=1;i<=6;++i) {
        g.players[0].supply=i==3?48:47;
        trial.before(g,{2,4,ExpansionMode::Conditional},{});
        ++g.round;
        CHECK(g.active_change(0)==(i==2 || i==4 ? Intervention::Settle:Intervention::None));
    }
}

Player construction_choice(int supply) {
    auto v=front_line();
    int town=v.home-1;
    v.cities.push_back(town);
    v.known.set(town);
    v.visible.set(town);
    v.memory[town]={Plain,Town,0};
    v.discovered.push_back(town);
    v.supply=supply;
    return v;
}

void opportunity_visibility() {
    auto v=construction_choice(48);
    auto a=decide(v,Policy::Expansion,Intervention::Settle);
    CHECK(a.site==v.home+4);
    OpportunityRun event;
    event.intervene=true;
    for(auto& p:event.rules) p.voters.fill({0,-1,false});
    auto copy=event;
    auto other=v;
    other.memory[v.home+6]={Ridge,Camp,-1};
    auto b=decide(other,Policy::Expansion,Intervention::Settle);
    event.choose(v,Policy::Expansion,16,a);
    copy.choose(other,Policy::Expansion,16,b);
    CHECK(a==b && a.work>=0 && a.site<0 && event.states==copy.states);
    CHECK(event.deferred==1 && event.changed==1 && event.rich==1);
    v.builder=a.work;
    event.executed(v,16);
    a=decide(v,Policy::Expansion,Intervention::Settle);
    event.choose(v,Policy::Expansion,17,a);
    CHECK(event.events==1 && a.site>=0);
    v.settler=dispatch(v,a.site);
    event.executed(v,17);
    CHECK(event.next_turn==1);
}

void opportunity_limits() {
    OpportunityRun trial;
    trial.intervene=true;
    for(auto& p:trial.rules) p.voters.fill({0,-1,false});
    auto tick=[&](Player v,int t) {
        auto order=decide(v,Policy::Expansion,t<=60?Intervention::Settle:Intervention::None);
        trial.choose(v,Policy::Expansion,t,order);
        return order;
    };
    tick(construction_choice(48),15);
    tick(construction_choice(48),121);
    auto cut=construction_choice(48);
    cut.memory[cut.home+2].land=Sea;
    tick(cut,30);
    auto poor=construction_choice(69);
    auto submitted=decide(poor,Policy::Expansion,Intervention::Settle);
    Conflict::muster(poor,poor.home);
    CHECK(poor.supply==37 && submitted.site>=0);
    trial.choose(poor,Policy::Expansion,30,submitted);
    CHECK(trial.events==0 && trial.shortfall==1 && trial.no_route==1);
    CHECK(tick(construction_choice(38),31).work>=0);
    CHECK(tick(construction_choice(47),40).work>=0);
    CHECK(tick(construction_choice(48),60).site>=0); // No third intervention
    CHECK(tick(construction_choice(48),61).work>=0);
    CHECK(trial.events==4 && trial.rich==2 && trial.changed==2);
    CHECK(trial.late==1 && trial.departures==1 && trial.deferred==1);
}

void first_choice() {
    auto act=[](OpportunityRun& event,Player v,int t) {
        auto order=decide(v,Policy::Expansion,t<=60?Intervention::Settle:Intervention::None);
        event.choose(v,Policy::Expansion,t,order);
        return order;
    };
    FirstChoice choice;
    choice.policy.voters.fill({2,48,true});
    OpportunityRun trial;
    trial.first=&choice;
    trial.allow_joint=true;
    // Affordable for just one order. Neither event consumes the learned choice.
    act(trial,construction_choice(38),16);
    act(trial,construction_choice(47),17);
    CHECK(trial.events==2 && choice.action==-1);
    auto one=act(trial,construction_choice(48),18);
    CHECK(one.site>=0 && one.work<0 && choice.action==0 && choice.view[16]==18);
    auto both=act(trial,construction_choice(48),19);
    CHECK(both.site>=0 && both.work>=0 && choice.view[16]==18 && choice.action==0);

    auto hidden=construction_choice(49);
    auto other=hidden;
    other.memory[hidden.home+6]={Ridge,Camp,-1};
    CHECK(!other.known[hidden.home+6]);
    FirstChoice a,b;
    a.policy=b.policy=choice.policy;
    OpportunityRun x,y;
    x.first=&a; y.first=&b;
    x.allow_joint=y.allow_joint=true;
    auto order=act(x,hidden,61);
    CHECK(order==act(y,other,61) && order.site>=0 && order.work>=0);
    CHECK(a.action==1 && b.action==1 && a.view==b.view && a.view.back()==0);
    FirstChoice late;
    late.policy=choice.policy;
    OpportunityRun z;
    z.first=&late;
    z.allow_joint=true;
    auto build=act(z,construction_choice(48),61);
    CHECK(late.action==0 && build.site<0 && build.work>=0);
}

void joint_execution() {
    Game g(135);
    for(int mask=0;mask<4;mask++) {
        JointRun run(mask,60,false);
        for(int id=0;id<majors;++id) {
            auto v=construction_choice(48);
            v.id=id;
            v.scout_wait=1;
            g.world.tiles[v.scout].feature=Empty;
            auto order=decide(v,Policy::Expansion,id==0?Intervention::Settle:Intervention::None);
            auto original=order;
            bool enabled=mask & (id==0?1:2);
            run.choose(v,Policy::Expansion,16,order);
            if(!enabled) CHECK(order==original);
            g.execute(v,order);
            run.executed(v,16);
            CHECK(v.supply==(enabled?0:id==0?10:38));
            CHECK((v.settler.pos>=0)==(enabled || id==0));
            CHECK((v.builder>=0)==(enabled || id!=0));
            CHECK(run.seats[id].completed==int(enabled));
            CHECK(run.seats[id].rich==1);
        }
    }
}

void joint_constraints() {
    auto decide_both=[](Player v,int turn) {
        JointRun run(3,60,false);
        auto order=decide(v,Policy::Expansion,turn<=60?Intervention::Settle:Intervention::None);
        run.choose(v,Policy::Expansion,turn,order);
        return order;
    };
    auto v=construction_choice(48);
    auto action=decide_both(v,16);
    CHECK(action.site>=0 && action.work>=0);
    v.memory[v.home+6]={Ridge,Camp,-1};
    CHECK(decide_both(v,16)==action);
    CHECK(decide_both(v,15).work<0);
    CHECK(decide_both(v,120).site>=0);
    CHECK(decide_both(v,121).site<0);
    v.memory[v.home+2].land=Sea;
    CHECK(decide_both(v,16).work<0);
    v=construction_choice(79);
    Conflict::muster(v,v.home);
    CHECK(v.supply==47 && decide_both(v,16).work<0);
    CHECK(decide_both(v,61).site<0);
    v=construction_choice(48);
    v.builder=v.home+1;
    CHECK(decide_both(v,16).work<0);
    v.builder=-1;
    v.settler.pos=v.home;
    CHECK(decide_both(v,16).site<0);
}

void supply_control() {
    Game equal(2250011,true,0), bonus(2250011,true,30);
    CHECK(equal.players==bonus.players);
    for(int i=0;i<majors;++i) {
        auto& a=equal.players[i];
        auto& b=bonus.players[i];
        a.supply=b.supply=0;
        a.troops[0]=b.troops[0]={a.home,5,0};
        // Recover gross income by adding back one unit's upkeep per turn.
        for(int t=1;t<=30;++t) {
            equal.grow(a);
            bonus.grow(b);
            int gross=a.supply+2*t;
            CHECK(100*(b.supply+2*t)+b.bonus_credit==gross*(i==0?100:130));
            CHECK(b.bonus_credit>=0 && b.bonus_credit<100);
            CHECK(a.population==b.population && a.knowledge==b.knowledge);
            if(i==0) CHECK(a==b);
        }
    }
}

Player corridor(int length) {
    Player v;
    v.knowledge=180;
    for(int x=0;x<=length;++x) {
        int p=tile(x,10);
        v.known.set(p);
        v.visible.set(p);
        v.discovered.push_back(p);
        v.memory[p]={Plain,Empty,-1};
    }
    v.cities={v.discovered.front()};
    v.memory[v.cities.front()]={Plain,Capital,0};
    v.memory[v.discovered.back()]={Plain,Town,1};
    return v;
}

void trade_paths() {
    auto v=corridor(15);
    CHECK(choose_route(v).length==15);
    CHECK(choose_route(corridor(16)).partner==-1);
    v.knowledge=179;
    CHECK(choose_route(v).partner==-1);
    v.knowledge=180;
    v.memory[tile(1,10)].land=Sea;
    CHECK(choose_route(v).length==15);
    v.memory[tile(2,10)].land=v.memory[tile(3,10)].land=Sea;
    CHECK(choose_route(v).partner==-1);
    v.knowledge=900;
    CHECK(choose_route(v).length==15);
    v.cities.push_back(tile(8,10));
    CHECK(choose_route(v).length==7);
    v.wars.set(1);
    CHECK(choose_route(v).partner==-1);
}

void trade_fog() {
    auto v=corridor(6);
    int p=v.discovered.back();
    v.visible.reset(p);
    CHECK(choose_route(v).partner==-1);
    v.visible.set(p);
    v.known.reset(tile(2,10));
    CHECK(choose_route(v).partner==-1);
    v.known.set(tile(2,10));
    auto a=choose_route(v);
    CHECK(a.partner==1);
    for(int q=0;q<cells;++q) if(!v.known[q]) v.memory[q]={Plain,Capital,3};
    CHECK(choose_route(v)==a);
    v.memory[p].feature=League;
    CHECK(choose_route(v).partner==-1);
}

void trade_settlement() {
    auto game=std::make_unique<Game>(56);
    auto& g=*game;
    auto& v=g.players[0];
    v=corridor(6);
    int dest=v.discovered.back();
    for(int p:v.discovered) g.world.tiles[p]=v.memory[p];
    TradeRoute c,b;
    Tourism::Counts control{},plus{};
    auto step=[&](int output) {
        ++g.round;
        c.advance(g,TradeMode::Control,output,control);
        b.advance(g,TradeMode::Plus,output,plus);
        CHECK(c.route==b.route && c.base==b.base && c.duration==b.duration);
    };
    step(3);
    CHECK(b.first==1 && b.starts==1 && !plus[1]);
    v.visible.reset(dest);
    step(2);
    CHECK(plus[1]==1 && !control[1]);
    g.world.tiles[dest].owner=2;
    step(20);
    CHECK(b.turns==2 && b.route.partner==-1 && v.memory[dest].owner==1);
    v.visible.set(dest);
    v.memory[dest]=g.world.tiles[dest];
    step(3);
    CHECK(plus[2]==0 && b.starts==2);
    v.wars.set(2);
    step(20);
    CHECK(b.turns==3 && b.route.partner==-1);
    v.wars.reset(2);
    step(1);
    CHECK(plus[2]==1 && plus[1]==1 && b.starts==3);
    v.eliminated=g.round;
    step(100);
    CHECK(b.turns==4 && !control[2]);
}

void trade_campaign() {
    Rules r;
    r.tourism=TourismMode::Normal;
    r.commerce=TradeMode::Control;
    int links=0;
    for(int seed=4350000;seed<4350025;++seed) {
        auto make=[&](TradeMode mode) {
            r.commerce=mode;
            auto c=std::make_unique<Campaign>(seed,Focus::Culture,true,0,r);
            c->game.navigation.enabled=true;
            return c;
        };
        auto a=make(TradeMode::Control),b=make(TradeMode::Plus);
        for(int t=1;t<=200;++t) {
            auto x=a->step(200),y=b->step(200);
            const auto& u=a->tourism;
            const auto& v=b->tourism;
            CHECK(u.trade.route==v.trade.route && u.met==v.met && u.sources==v.sources);
            CHECK(a->game.players==b->game.players);
            for(int i=0;i<majors;++i) for(int j=0;j<majors;++j)
                CHECK(v.pressure[i][j]-u.pressure[i][j]==(i==0?v.trade.base[j]/4:0));
            if(v.trade.route.partner>=0) {
                CHECK(v.met[0][v.trade.route.partner]);
                ++links;
            }
            if(x.reason!=Finish::Running || y.reason!=Finish::Running) break;
        }
    }
    CHECK(links>0);
}

void source_timing() {
    Tourism t;
    TourismLog log;
    t.alive.set(0).set(1).set(2);
    t.sources[0]={4,0,0};
    log.sample(t,1);
    t.met[0].set(1);
    t.sources[0]={6,3,0};
    log.sample(t,2);
    t.sources[0]={8,3,4};
    t.foreign[0]=1;
    log.sample(t,3);
    CHECK((log.first==TourismLog::Totals{1,2,3}));
    CHECK(log.first_visitor==3);
    CHECK((log.produced==TourismLog::Totals{18,6,4}));
    CHECK(log.links[1].contact==2 && !log.links[2].contact);
    CHECK((log.links[1].before==TourismLog::Totals{4,0,0}));
    CHECK((log.links[1].sent==TourismLog::Totals{14,6,4}));
    CHECK(log.links[2].before==log.produced);
}

void source_elimination() {
    Tourism t;
    TourismLog log;
    t.alive.set(0).set(1).set(2);
    t.met[0].set(1);
    t.sources[0]={8,3,4};
    log.sample(t,1);
    t.alive.reset(1);
    t.met[0].set(2);
    log.sample(t,2);
    t.alive.reset(0);
    log.sample(t,3);
    CHECK((log.produced==TourismLog::Totals{16,6,8}));
    CHECK(log.links[1].sent==log.links[2].sent);
    CHECK(log.links[1].sent==log.links[2].before);
    CHECK(!log.links[1].before[0] && !log.first_visitor);
    CHECK(log.links[1].sent[1]==3);
}

void source_passive() {
    Rules r;
    r.commerce=TradeMode::Plus;
    r.tourism=TourismMode::Normal;
    for(int seed=4450000;seed<4450025;++seed) {
        auto a=std::make_unique<Campaign>(seed,Focus::Culture,true,0,r);
        auto b=std::make_unique<Campaign>(seed,Focus::Culture,true,0,r);
        a->game.navigation.enabled=b->game.navigation.enabled=true;
        TourismLog log;
        for(int turn=1;turn<=200;++turn) {
            auto x=a->step(200),y=b->step(200);
            const auto& t=b->tourism;
            log.sample(t,turn);
            CHECK(x.reason==y.reason && a->game.players==b->game.players);
            CHECK(a->tourism.pressure==t.pressure && a->tourism.met==t.met);
            for(int j=1;j<majors;++j) {
                const auto& link=log.links[j];
                int sum=t.trade.extra[j];
                for(int k=0;k<3;++k) {
                    sum+=link.sent[k];
                    if(t.alive[j]) CHECK(link.before[k]+link.sent[k]==log.produced[k]);
                }
                CHECK(sum==t.pressure[0][j]);
            }
            if(x.reason!=Finish::Running) break;
        }
    }
}

void writer_roster() {
    WriterRace::Pool cache{5,4,5,5,6,2,2};
    CHECK(WriterRace::cost(4,cache)==30 && WriterRace::cost(4)==60);
    CHECK(WriterRace::cost(8,cache)==60 && WriterRace::cost(9,cache)==120);
    CHECK(WriterRace::cost(28,cache)==660 && WriterRace::cost(29,cache)==0);
    auto g=std::make_unique<Game>(5);
    g->conflict.industry.resize(cells);
    WriterRace race;
    race.pool=cache;
    race.points[0]=60;
    for(int t=1;t<=3;++t) { g->round=t; race.advance(*g); }
    CHECK(race.first==1 && race.second==2 && race.hired[0]==2 && race.waiting[0]==4);
}

void writer_pool() {
    CHECK(WriterRace::cost(0)==30 && WriterRace::cost(3)==30);
    CHECK(WriterRace::cost(4)==60 && WriterRace::cost(24)==660 && !WriterRace::cost(25));
    auto g=std::make_unique<Game>(7);
    g->conflict.industry.resize(cells);
    WriterRace race;
    for(int i:{0,1}) g->conflict.industry[g->players[i].home].theatre=true;
    for(g->round=1;g->round<=14;++g->round) race.advance(*g);
    CHECK(race.awarded==0 && race.points[0]==28);
    race.advance(*g);
    CHECK(race.awarded==1 && race.hired[0]+race.hired[1]==1);
    ++g->round;
    race.advance(*g);
    CHECK(race.hired[0]==1 && race.hired[1]==1);
    for(int i:{0,1}) CHECK(g->conflict.industry[g->players[i].home].books==2);
    CHECK(race.points[0]==2 && race.points[1]==2);
}

void writer_slots() {
    auto g=std::make_unique<Game>(8);
    g->conflict.industry.resize(cells);
    WriterRace race;
    auto& v=g->players[0];
    auto& c=g->conflict.industry[v.home];
    c.theatre=c.museum=true;
    c.books=1;
    race.points[0]=27;
    g->round=1;
    race.advance(*g);
    CHECK(race.first==1 && c.books==2 && race.waiting[0]==1);
    Attractions a;
    collect(c,900,a,true);
    CHECK(a.writing==8 && !c.writing_age && c.dig_age==1);
    race.awarded=25;
    c.books=0;
    ++g->round;
    race.advance(*g);
    CHECK(c.books==1 && !race.waiting[0] && race.awarded==25);
}

void seat_visibility() {
    auto a=std::make_unique<Game>(888,true,0);
    for(int i=0;i<majors;++i) {
        auto b=std::make_unique<Game>(*a);
        auto& v=a->players[i];
        auto& w=b->players[i];
        v.knowledge=w.knowledge=900;
        for(int p=0;p<cells;++p) if(distance(v.home,p)>4) {
            b->world.tiles[p]={Sea,Capital,(i+1)%majors};
        }
        b->players[(i+1)%majors].troops[0].hp=5;
        b->players[(i+1)%majors].troops[0].pos=a->players[(i+1)%majors].home;
        a->observe(v);
        b->observe(w);
        CHECK(v==w);
        CHECK(decide(v,Policy::Adaptive,Intervention::None)==decide(w,Policy::Adaptive,Intervention::None));
        CHECK(Strategy{}.orders(v)==Strategy{}.orders(w));
        CHECK(choose_route(v)==choose_route(w));
        Navigation x,y;
        x.enabled=y.enabled=true;
        CHECK(x.direction(v,2)==y.direction(w,2));
    }
}

void seat_access() {
    auto game=std::make_unique<Game>(42,true,0);
    auto& g=*game;
    Tourism t;
    for(int i=0;i<majors;++i) {
        int j=(i+1)%majors;
        auto& v=g.players[i];
        v=corridor(6);
        v.id=i;
        v.scout=v.home=v.cities.front();
        int dest=v.discovered.back();
        v.memory[v.home].owner=i;
        v.memory[dest].owner=j;
        v.memory[tile(1,10)].land=Sea;
        auto& nav=g.navigator(i);
        nav.enabled=true;
        CHECK(nav.direction(v,-1)==0);
        CHECK(nav.can_enter(v,tile(1,10)));
        CHECK(choose_route(v)==(Connection{v.home,dest,j,6}));
        v.visible.reset(dest);
        CHECK(choose_route(v).partner<0);
        v.visible.set(dest);
        for(int p:v.discovered) g.world.tiles[p]=v.memory[p];
        auto& route=t.merchant(i);
        g.round=i+1;
        route.advance(g,TradeMode::Plus,5,t.pressure[i],i);
        CHECK(route.first==i+1 && t.pressure[i][j]==1);
        v.visible.reset(dest);
        route.advance(g,TradeMode::Plus,3,t.pressure[i],i);
        CHECK(route.turns==2 && t.pressure[i][j]==2);
        g.world.tiles[v.home].owner=j;
        route.advance(g,TradeMode::Plus,8,t.pressure[i],i);
        CHECK(route.route.partner<0 && route.turns==2);
    }
    for(int i=0;i<majors;++i) CHECK(t.merchant(i).first==i+1);
}

int main() {
    seat_visibility();
    seat_access();
    writer_roster();
    writer_pool();
    writer_slots();
    source_timing();
    source_elimination();
    source_passive();
    trade_paths();
    trade_fog();
    trade_settlement();
    trade_campaign();
    single_declaration();
    repeat_observation();
    declaration_choice();
    declaration_visibility();
    independent_thresholds();
    declaration_observation();
    outbreak_commands();
    outbreak_passive();
    mobilize_once();
    mobilize_visibility();
    peacetime_training();
    combined_orders();
    first_choice();
    supply_control();
    joint_execution();
    joint_constraints();
    opportunity_visibility();
    opportunity_limits();
    expansion_visibility();
    expansion_windows();
    timing_windows();
    timing_controls();
    choice_boundary();
    choice_visibility();
    arena_policies();
    arena_visibility();
    strategy_controls();
    strategy_observation();
    strategy_baselines();
    field_actions();
    field_occupation();
    field_visibility();
    field_finance();
    late_regional_wins();
    rotation_and_audit();
    study_fog();
    study_controls();
    sail_technology();
    sail_visibility();
    sail_movement();
    sail_history();
    tourism_links();
    tourism_onset();
    reach_visibility();
    border_growth();
    border_race();
    border_capture();
    border_fog();
    border_settlement();
    border_sites();
    border_invariants();
    resort_clock_events();
    resort_clock_passive();
    resort_sites();
    resort_builder();
    tourism_scales();
    tourist_race();
    tourist_visibility();
    tourist_sources();
    tourism_control();
    culture_milestones();
    culture_passive();
    industry_and_capture();
    campaign_visibility();
    technology_and_diplomacy();
    campaign_endings();
    geography();
    fog();
    hidden_conflict();
    transit();
    mechanic_checks();
    military_visibility();
    siege();
    battle_invariants();
    replay_and_population();
    std::cout<<"87 suites passed: border growth, disputes, conquest, fog, settlement, resort ranges, ownership, resort clock events, resort clock passive, resort sites, resort builder, tourism scales, seat visibility, seat access, writer roster, writer pool, writer slots, source timing, source elimination, source passive, trade paths, trade fog, trade settlement, trade campaign, sail technology, sail visibility, sail movement, sail history, tourism links, tourism onset, reach visibility, tourist race, tourist visibility, tourist sources, tourism control, culture milestones, passive culture log, single declaration, repeat observation, declaration choice, declaration visibility, independent thresholds, declaration observation, declaration orders, passive outbreak log, mobilization, mobilization visibility, peacetime training, combined orders, first decision, supply control, joint execution and constraints, opportunity visibility and limits, expansion visibility and windows, timing windows and controls, choice boundary and visibility, arena policies and visibility, strategy controls, observation, baselines, tactics, garrison, field visibility, upkeep, late regional wins, rotation, capital audit and policy, controls, industry, campaign visibility, diplomacy, endings, military visibility, siege, battle invariants, transit, geography, fog, hidden settlement conflict, raids, replay\n";
}
