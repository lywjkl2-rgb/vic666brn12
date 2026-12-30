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
    g.world.tiles[p]={Plain,Empty,-1};
    v.scout=p;
    g.observe(v);
    v.scout=origin;
    v.supply=50;
    g.observe(v);
    Game other=g;
    other.world.tiles[p]={Plain,Town,3};
    other.observe(other.players[0]);
    CHECK(other.players[0]==v);
    CHECK(decide(other.players[0],Policy::Expansion)==decide(v,Policy::Expansion));
    Action a;
    a.site=p;
    other.execute(other.players[0],a);
    CHECK(other.players[0].blocked[p]);
    CHECK(other.players[0].memory[p]==v.memory[p]);
    CHECK(other.players[0].supply==50);
}

void mechanic_checks() {
    Game g(1);
    auto& v=g.players[0];
    for(int base:g.world.bases) g.world.tiles[base].feature=Empty;
    int p=tile(v.scout%width+3,v.scout/width);
    g.world.bases[0]=p;
    g.world.tiles[p]={Plain,Camp,-1};
    g.round=5;
    g.advance_patrols();
    CHECK(v.warnings==1 && v.raids==0);
    g.round=g.patrols[0].due;
    g.advance_patrols();
    CHECK(v.raids==1 && v.warnings==0 && v.losses==1);
    g.round=20;
    g.advance_patrols();
    CHECK(v.warnings==1);
    v.scout=p;
    v.guards=1;
    g.execute(v,{});
    CHECK(v.cleared==1 && v.warnings==0);
    CHECK(v.invitations & (1<<Vanguard));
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
            CHECK(a.players==b.players && a.world.tiles==b.world.tiles);
            for(auto& v:off.players) CHECK(!v.invitations && v.order==Unaffiliated);
            for(auto& v:a.players) {
                CHECK(v.guards>=0 && v.food>=0 && v.supply>=0);
                CHECK(v.population>=int(v.cities.size()) && v.cities.size()<=max_cities);
                CHECK(v.known.count()==v.discovered.size());
                CHECK((v.visible & ~v.known).none());
                CHECK(v.warnings==std::count_if(a.patrols.begin(),a.patrols.end(),
                    [&](auto r){return r.target==v.id;}));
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
    mechanic_checks();
    replay_and_population();
    std::cout<<"5 suites passed: geography, fog, hidden settlement conflict, raids, replay\n";
}
