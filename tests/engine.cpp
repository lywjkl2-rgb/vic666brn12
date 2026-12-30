#include "simulation.hpp"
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

void replay_and_population() {
    std::set<Order> orders;
    for(int seed=0;seed<100;seed++) {
        Game a(seed), b(seed), off(seed,false);
        CHECK(a.world.tiles==off.world.tiles);
        for(int t=1;t<=50;t++) {
            a.step(Policy::Adaptive);
            b.step(Policy::Adaptive);
            off.step(Policy::Adaptive);
            CHECK(a.players==b.players && a.world.tiles==b.world.tiles && a.patrols==b.patrols);
            for(auto& v:off.players) CHECK(!v.invitations && v.order==Unaffiliated);
            for(auto& v:a.players) {
                CHECK(v.guards>=0 && v.food>=0 && v.supply>=0);
                CHECK(v.population>=int(v.cities.size()) && v.cities.size()<=max_cities);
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

int main() {
    geography();
    fog();
    hidden_conflict();
    transit();
    mechanic_checks();
    replay_and_population();
    std::cout<<"6 suites passed: transit, geography, fog, hidden settlement conflict, raids, replay\n";
}
