#pragma once

// COCO-80 uses the zero-based class index 14 for bird.
constexpr float birdUploadThreshold = 0.65f;
constexpr float directBirdThreshold = 0.80f;

// Keep candidates for the local viewer, but do not transmit person detections.
template<class Results>
bool has_person(const Results &objects) {
    for (const auto &object : objects)
        if (object.category == 0 && object.score >= .40f) return true;
    return false;
}

enum class Gate { None, Person, Confirm, Allow };
struct Confirmation {
    int x = 0, y = 0, w = 0, h = 0;
    long long when = 0;
    Gate assess(float score, bool person, int left, int top, int width, int height, long long now) {
        if (score < birdUploadThreshold || width <= 0 || height <= 0 || person) {
            when = 0;
            return person && score >= birdUploadThreshold ? Gate::Person : Gate::None;
        }
        bool same = when && now >= when && now - when <= 8000000 &&
                    left < x+w && x < left+width && top < y+h && y < top+height;
        when = now;
        x = left; y = top; w = width; h = height;
        return same || score >= directBirdThreshold ? Gate::Allow : Gate::Confirm;
    }
};

template<class Results>
const typename Results::value_type *best_bird(const Results &results) {
    const typename Results::value_type *best = nullptr;
    for (const auto &object : results) {
        if (object.category == 14 && object.score > 0 && object.score <= 1.0f &&
            (!best || object.score > best->score)) best = &object;
    }
    return best;
}
