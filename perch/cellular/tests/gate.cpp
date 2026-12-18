#include "../main/bird_gate.hpp"
#include <cassert>
#include <initializer_list>

struct Box { int category; float score; };
static float test(std::initializer_list<Box> boxes) {
    auto *bird = best_bird(boxes);
    return bird ? bird->score : 0;
}
int main() {
    assert(test({}) == 0);
    assert(has_person(std::initializer_list<Box>{{0, .70f}, {14, .92f}}));
    assert(!has_person(std::initializer_list<Box>{{15, .84f}, {14, .92f}}));
    Confirmation check;
    auto gate=[&](float score, long long stamp, int left=320, bool person=false) {
        return check.assess(score,person,left,252,122,99,stamp);
    };
    assert(gate(.731f, 1000000)==Gate::Confirm);
    assert(gate(.731f,17000000)==Gate::Confirm);
    assert(gate(.731f,19000000,90)==Gate::Confirm);
    assert(gate(.731f,21000000,93)==Gate::Allow);
    assert(gate(.925f,24000000,93,true)==Gate::Person);
    assert(gate(.700f,26000000,93)==Gate::Confirm);
    assert(gate(.200f,29000000,93)==Gate::None);
    assert(gate(.700f,31000000,93)==Gate::Confirm);
    assert(gate(.800f,35000000)==Gate::Allow);
    assert(test({{0, .99f}, {15, .95f}}) == 0);
    assert(test({{14, .64f}, {15, .98f}}) == .64f);
    assert(test({{14, .64f}}) < birdUploadThreshold);
    assert(test({{14, .65f}}) >= birdUploadThreshold);
    assert(test({{14, .65f}}) == .65f);
    assert(test({{14, .69f}, {0, .99f}, {14, .88f}}) == .88f);
}
