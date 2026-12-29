#pragma once
#include "spec_ctl.h"

// A per-request proposal source for greedy Qwen4. The prompt is immutable.
// No state from the target (logits, hidden rows, recurrent cache) lives here.
struct PromptCopy {
    g9::LookupIndex source;
    int cursor = -1;
    int start = -1;
    int cycles = 0, proposed = 0, kept = 0;
    bool bridge = false;
    bool retry = false;

    // Last observed single-token substitution. Require a matching token
    // on the right so that a changed name won't also change unrelated uses.
    int32_t from = -1, to = -1, right = -1;

    int offer(const std::vector<int32_t>& history, int cap, int32_t* out) {
        const auto& prompt = source.tok;
        const int size = (int)prompt.size(), n = (int)history.size();
        if (cap < 3 || n < 3) return 0;
        int count = 0;
        g9::LookupCtl::find_ix(source, false, [&](int i){ return history[i]; },
                               n, out, cap, count, start);
        // Reacquire the prompt after a local change. Only trust short
        // matches near the projected cursor of a verified copy.
        if (!count && cursor >= 0) {
            for (int delta : {0, -1, 1, -2, 2}) {
                int pos = cursor + delta;
                if (pos < 3 || pos >= size) continue;
                if (!(retry && delta == 0) &&
                    !std::equal(history.end()-3, history.end(), prompt.begin()+pos-3)) continue;
                start = pos;
                count = std::min(cap, size-pos);
                std::copy_n(prompt.data()+pos, count, out);
                break;
            }
        }
        retry = false;
        if (count < 3) return 0;
        if (bridge && from >= 0) {
            for (int i = 0; i < count && start+i+1 < size; ++i)
                if (out[i] == from && prompt[start+i+1] == right) out[i] = to;
        }
        return count;
    }

    // Only the verified prefix and target correction advance the cursor.
    void observe(int count, int accepted, int32_t correction) {
        if (!count) {
            if (cursor >= 0) cursor += accepted + 1;
            return;
        }
        ++cycles;
        proposed += count;
        kept += accepted;
        cursor = accepted >= 2 ? start + accepted + 1 : -1;
        if (bridge && accepted >= 2 && accepted < count && cursor < (int)source.tok.size()) {
            // Speculate through one substitution. A second miss disarms it.
            retry = true;
            from = source.tok[cursor-1];
            to = correction;
            right = source.tok[cursor];
        }
    }
};
