#pragma once
#include "body_slots_player_api.h"
#include <cstring>

namespace body_slots::player {
enum class Language { Game, English, Russian };
namespace messages {
struct Text {
    const char* en;
    const char* ru;
    const char* get(bool russian) const { return russian ? ru : en; }
};
inline constexpr Text unavailable{"action unavailable", "действие недоступно"};
inline constexpr Text stored{"stored", "сохранено"};
inline constexpr Text conflict{"conflicting actions", "конфликт действий"};
inline constexpr Text assigned{"assigned", "назначено"};
inline constexpr Text empty{"empty slot", "слот"};
inline constexpr Text move{"move your hand and release the button", "переместите руку и отпустите кнопку"};
inline constexpr Text cleared{"item and position reset", "назначение и положение сброшены"};
inline constexpr Text moved{"position saved", "положение сохранено"};
inline constexpr Text pickup{"pickup unconfirmed", "подбор не подтверждён"};
inline constexpr Text stillEquipped{"item still equipped", "оружие осталось в руке"};
inline constexpr Text missing{"out of stock", "нет предмета в инвентаре"};
inline constexpr Text equipped{"equipped", "экипировано"};
inline constexpr Text equip{"equip unconfirmed", "экипировка не подтверждена"};
inline constexpr Text drop{"withdrawal unconfirmed", "выдача не подтверждена"};
inline constexpr Text caught{"in hand", "в руке"};
inline constexpr Text other{"in the other hand", "в другой руке"};
inline constexpr Text nearby{"item nearby", "предмет рядом"};
inline constexpr Text grab{"grab unconfirmed", "захват не подтверждён"};

// Translate only untouched stock labels. Custom names, persistence keys
// and any external mod's strings remain byte-identical.
inline void localize(PlayerSlot& slot, bool russian) {
    if (russian) return;
    struct Name { const char* key; Text label; };
    constexpr Name stock[]={
        {"waist.left",{"Left hip","Левый пояс"}},
        {"waist.right",{"Right hip","Правый пояс"}},
        {"chest.left",{"Left chest","Слева на груди"}},
        {"chest.right",{"Right chest","Справа на груди"}}
    };
    for (const auto& name : stock) {
        if (std::strcmp(slot.definition.key,name.key) || std::strcmp(slot.label,name.label.ru)) continue;
        std::memset(slot.label,0,sizeof(slot.label));
        std::memcpy(slot.label,name.label.en,std::strlen(name.label.en));
        break;
    }
}
} // namespace messages
} // namespace body_slots::player
