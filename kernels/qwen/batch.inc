        // Optional benchmark input. Each line contains a mode and a prompt stem.
        // Reset before every prefill, including repeated prompts.
        const bool batch_test = getenv("IMPACT_BATCH") != nullptr;
        std::string mode, stem;
        while (!batch_test || std::cin >> mode >> stem) {
            if (batch_test) {
                std::ifstream input(stem + ".prompt");
                if (!input) return 2;
                std::stringstream buf;
                buf << input.rdbuf();
                toks = tx.chat_tokens({{"user", buf.str()}}, true, think, &rendered);
                if (toks.empty() || toks.size() + n_gen + NM > (size_t)n_ctx) return 2;
                m.reset();
                fprintf(stderr, "case %s %s\n", mode.c_str(), stem.c_str());
                for (auto k : {"IMPACT_COPY", "G9_SUFFIX", "G9_NGRAM"}) unsetenv(k);
                if (mode == "suffix") {
                    setenv("G9_SUFFIX", "1", 1);
                    setenv("G9_NGRAM", "0", 1);
                } else if (mode == "copy") setenv("IMPACT_COPY", "1", 1);
                else if (mode == "bridge") setenv("IMPACT_COPY", "2", 1);
                else if (mode != "base" && mode != "wide") return 2;
            }
