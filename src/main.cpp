#include "simulation.hpp"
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

static void metrics(std::ostream& out, int seed, const Player& v) {
    out<<seed<<','<<v.round<<','<<v.cities.size()<<','<<v.second_city<<','
       <<v.population<<','<<v.supply<<','<<v.knowledge<<','<<v.guards<<','
       <<v.discovered.size()<<','<<v.contacts<<','<<v.warnings<<','<<v.raids<<','
       <<v.losses<<','<<v.breaches<<','<<v.cleared<<','
       <<v.improvements<<','<<v.interceptions<<','<<v.failed_sites<<','
       <<v.first_warning<<','<<v.first_raid<<','<<v.joined_turn<<','<<v.order;
}

static void snapshot(std::ostream& out, int seed, const Player& v) {
    out<<"{\"metrics\":[";
    metrics(out,seed,v);
    out<<"],\"settler\":"<<v.settler.pos<<",\"builder\":"<<v.builder<<",\"threats\":[";
    for(size_t i=0;i<v.threats.size();i++) out<<(i?",":"")<<v.threats[i];
    out<<"],\"scout\":"<<v.scout<<",\"city_tiles\":[";
    for(size_t i=0;i<v.cities.size();i++) out<<(i?",":"")<<v.cities[i];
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
    if(argc!=9) throw std::invalid_argument(
        "usage: frontier FIRST_SEED GAMES ROUNDS THREADS SOCIETIES POLICY TRACE RIVAL_BONUS");
    int seed=number(argv[1],0,2000000000), count=number(argv[2],1,1000000);
    int rounds=number(argv[3],1,250), threads=number(argv[4],1,64);
    bool societies=number(argv[5],0,1);
    Policy policy=Policy(number(argv[6],0,2));
    bool trace=number(argv[7],0,1);
    int bonus=number(argv[8],0,100);
    if(trace) {
        if(count!=1) throw std::invalid_argument("trace requires exactly one episode");
        Game game(seed,societies,bonus);
        snapshot(std::cout,seed,game.players[0]);
        for(int i=0;i<rounds;i++) {
            game.step(policy);
            snapshot(std::cout,seed,game.players[0]);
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
                Game game(seed+i,societies,bonus);
                for(int t=0;t<rounds;t++) game.step(policy);
                std::ostringstream out;
                metrics(out,seed+i,game.players[0]);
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
               "seen,contacts,warnings,raids,losses,breaches,cleared,improvements,interceptions,failed_sites,first_warning,first_raid,joined_turn,society\n";
    for(auto& row:rows) std::cout<<row<<'\n';
    std::cerr<<seconds<<'\n';
} catch(const std::exception& e) {
    std::cerr<<e.what()<<'\n';
    return 1;
}
