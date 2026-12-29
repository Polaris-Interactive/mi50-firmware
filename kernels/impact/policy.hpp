#pragma once
#include <iostream>
#include <fstream>
#include <algorithm>
inline int choose(const float *confidence, int count) {
    float prob=1, expected=1, best=0;
    int width=count;
    for(int i=1;i<=count;++i) {
        prob*=confidence[i-1];
        expected+=prob;
        if ((i%2==1 || i==count) && expected/(33+i*2.7f)>best) {
            best=expected/(33+i*2.7f);
            width=i;
        }
    }
    return width;
}
