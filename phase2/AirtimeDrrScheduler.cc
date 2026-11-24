#include "AirtimeDrrScheduler.h"

#include <algorithm>

namespace ca2 {

Define_Module(AirtimeDrrScheduler);

void AirtimeDrrScheduler::initialize(int stage)
{
    AirtimeSchedulerBase::initialize(stage);
    if (stage == INITSTAGE_LOCAL) {
        quantum = par("quantum");
        if (quantum <= SIMTIME_ZERO)
            throw cRuntimeError("The airtime quantum must be positive");
        deficit.assign(getNumQueues(), SIMTIME_ZERO);
        WATCH_VECTOR(deficit);
    }
}

// Called once each time the MAC takes a frame. Return the index of the queue
// to serve, or -1 if every queue is empty. Available helpers (see
// AirtimeSchedulerBase.h): getNumQueues(), hasPacket(i), headAirtime(i).
int AirtimeDrrScheduler::schedulePacket()
{
    const int n = getNumQueues();
    bool hasAny = false;
    for (int i = 0; i < n; i++) {
        if (hasPacket(i))
            hasAny = true;
    }
    if (!hasAny) {
        std::fill(deficit.begin(), deficit.end(), SIMTIME_ZERO);
        return -1;
    }

    while (true) {
        if (!hasPacket(current)) {
            deficit[current] = SIMTIME_ZERO;
            current = (current + 1) % n;
        }
        else if (deficit[current] <= SIMTIME_ZERO) {
            deficit[current] += quantum;     // (d) one quantum per round
            current = (current + 1) % n;
        }
        else {
            deficit[current] -= headAirtime(current);
            return current;
        }
    }
}

} // namespace ca2
