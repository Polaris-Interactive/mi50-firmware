#include <cassert>
#include "prompt_copy.hpp"

int main() {
    PromptCopy copy;
    copy.bridge = true;
    const std::vector<int32_t> input = {1,2,3,4,5,6,7,8,9,10,11,12,9,10,15,16,17,18,19};
    copy.source.extend(input);
    int32_t draft[7];
    std::vector<int32_t> history = {42,1,2,3,4,5,6};
    assert(copy.offer({}, 7, draft) == 0);
    assert(copy.offer(history, 2, draft) == 0);
    assert(copy.offer(history, 7, draft) == 7 && draft[0] == 7);
    // Verified 7 and 8, then target chose 99 instead of 9.
    copy.observe(7, 2, 99);
    history.insert(history.end(), {7,8,99});
    assert(copy.offer(history, 7, draft) == 7);
    assert(draft[0] == 10 && draft[3] == 99 && draft[4] == 10);
    // A rejection must not cause unbounded retries.
    copy.observe(7, 0, 123);
    history.push_back(123);
    assert(copy.offer(history, 7, draft) == 0);
    assert(copy.kept == 2 && copy.proposed == 14);
    // Respect the end of the source and context cap.
    assert(copy.offer({42,10,11,12,9,10,15}, 3, draft) == 3);
    assert(copy.offer({42,12,9,10,15,16,17}, 7, draft) == 0);
}
