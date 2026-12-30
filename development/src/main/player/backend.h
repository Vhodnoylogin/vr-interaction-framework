#pragma once
#include "body_slots_player_api.h"
#include "body_slots_stock_grab_api.h"
#include <string_view>
#include <span>
#include <vector>

namespace HiggsPluginAPI { struct IHiggsInterface001; }

namespace body_slots::player::backend {
using Id = std::uint32_t;
bool connect();
bool russianGame();
bool active();
bool nativeAction(Id side);
void listenForClaims();
void bindHands(HiggsPluginAPI::IHiggsInterface001& hands);
Id reservedHands();
void pulse(Id device, unsigned duration);
void notice(const char* label, std::string_view action, Id base = 0);
void log(std::string_view message);
Id category(Id base);
Id equipped(Id side);
bool offhand(Id side);
bool usesBoth(Id equipped);
Id copies(Id base);
std::vector<PlayerStock> choices(Id mask);
struct Preview {
    Id form, count;
    char model[192];
};
void stock(std::span<Preview> items);
bool take(const StockGrabIdentity& object, const float* where);
bool stow(Id side, Id equipped);
bool equip(Id side, Id base);
StockGrabIdentity drop(Id base, const float* where);
bool ready(const StockGrabIdentity& object, const float* hand);
} // namespace body_slots::player::backend
