/* 自作ユニット基板の一次生存確認用の最小ファーム。
 *
 * 目的は「MCUが起動してコードを実行している」ことを目視で確定させることだけ。
 * CAN・SPI・AMT22・Flash は一切触らないので、周辺回路の実装状態に依存しない。
 *
 * 依存を意図的に減らしてある:
 *   - クロックは reset 直後の HSI 16MHz のまま。水晶 Y1 が発振しなくても動く。
 *   - 点滅は LED_RUN = PA5 (R20 -> D8 緑)。NUCLEO の LD2 と同じピンなので、
 *     NUCLEO へ書いても同じ挙動になり、対照試験に使える。
 *
 * 点滅パターンは 200ms ON / 800ms OFF の非対称。電源やクロックの異常で
 * 意図せず高速点滅した場合と、正常動作とを目視で区別するため。
 */
#include "platform/clock.h"
#include "platform/gpio.h"
#include "platform/stm32g4xx_min.h"

enum {
    BLINK_ON_MS = 200U,
    BLINK_OFF_MS = 800U,
};

int main(void)
{
    clock_init();
    board_io_init();

    /* Custom carrier: COMM=PB10 (D9), ERR=PB11 (D10), active high.
     * Drive both inactive; leaving their reset analog mode can illuminate
     * an otherwise undriven indicator. Set the latch before output mode.
     * Keep this LED-only policy out of the shared board/control adapter. */
    RCC->AHB2ENR |= RCC_AHB2ENR_GPIOBEN;
    (void)RCC->AHB2ENR;
    GPIOB->BSRR = (1UL << (10U + 16U)) | (1UL << (11U + 16U));
    GPIOB->OTYPER &= ~((1UL << 10U) | (1UL << 11U));
    GPIOB->PUPDR &= ~((3UL << 20U) | (3UL << 22U));
    GPIOB->MODER = (GPIOB->MODER & ~((3UL << 20U) | (3UL << 22U))) |
                   (1UL << 20U) | (1UL << 22U);

    for (;;) {
        status_led_write(true);
        clock_delay_ms(BLINK_ON_MS);
        status_led_write(false);
        clock_delay_ms(BLINK_OFF_MS);
    }
}
