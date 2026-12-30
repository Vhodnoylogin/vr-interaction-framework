// Compile with the example and public SDK headers only. Test in a fresh
// process, without linking BodySlots or entering SKSE or the game.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include "body_slots_input_client.h"
#include <cstdio>

namespace signal_example { body_slots::Status RegisterSignals(); }
namespace food_slot_example { body_slots::Status RegisterFoodSlot(); }

namespace {
int fail(const char* message) {
    std::fprintf(stderr, "%s\n", message);
    return 1;
}
}

int wmain(int argc, wchar_t** argv) {
    using namespace body_slots;
    using food_slot_example::RegisterFoodSlot;
    if (argc != 2) return fail("Expected the absolute path to BodySlots.dll");
    if (FindPlayerService() || FindPlayerReceipts() || FindPlayerInput() ||
        signal_example::RegisterSignals()!=Status::Unavailable || RegisterFoodSlot() != Status::Unavailable)
        return fail("Unexpected service before loading the plugin");
    // Keep both the DLL and the example's callbacks alive until process exit.
    if (!LoadLibraryExW(argv[1], nullptr, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32))
        return fail("Could not load the player plugin");
    const auto* api = FindPlayerService();
    const auto copy = FindPlayerReceipts();
    if (!api || !copy) return fail("Could not discover Player v1 and its optional receipt export");
    PlayerReceipts receipts{sizeof(PlayerReceipts), kPlayerReceiptsVersion};
    if (copy(&receipts) != Status::Unavailable || receipts.epoch || receipts.frame)
        return fail("Unexpected receipt frame before world startup");
    for (const auto& hand : receipts.hands)
        if (hand.operation || hand.event.sequence || hand.heldBy)
            return fail("Unexpected hand result before world startup");
    if (RegisterFoodSlot() != Status::Ok) return fail("Slot registration failed");
    if (RegisterFoodSlot() != Status::Conflict) return fail("Duplicate slot registration was not rejected");
    if (!FindPlayerInput() || signal_example::RegisterSignals()!=Status::Ok ||
        signal_example::RegisterSignals()!=Status::Conflict) return fail("Input discovery or registration failed");
    PlayerView view{sizeof(PlayerView), kPlayerApiVersion};
    if (api->CopyState(nullptr, 0, &view) != Status::Unavailable)
        return fail("Slot registration fabricated a world frame");
    return 0;
}
