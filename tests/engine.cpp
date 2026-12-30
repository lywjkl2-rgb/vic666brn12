#include "campaign.hpp"
#include <iostream>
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

int main() {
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
    std::cout<<"13 suites passed: industry, campaign visibility, diplomacy, endings, military visibility, siege, battle invariants, transit, geography, fog, hidden settlement conflict, raids, replay\n";
}
