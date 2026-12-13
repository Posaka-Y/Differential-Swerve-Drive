#if defined(WAVE_WORKER) || defined(APP_UPDATE_WAVE)
#include "platform/update_wave.h"
#endif
#include "protocol/drive_update.h"
#include <string.h>

enum {
    OK, HARDWARE, WRONG_UID, SIZE, SESSION, OFFSET, CRC, IMAGE, FLASH_FAILED
};

static uint32_t word(const uint8_t *p)
{
    return p[0] | (uint32_t)p[1]<<8 | (uint32_t)p[2]<<16 | (uint32_t)p[3]<<24;
}

uint32_t update_crc(const uint8_t *image, uint32_t size)
{
    uint32_t crc = UINT32_MAX;
    while (size--) {
#ifdef WAVE_WORKER
        if (!(size & 31U)) wave_service();
#endif
        crc ^= *image++;
        for (unsigned bit = 0; bit < 8; bit++)
            crc = (crc >> 1) ^ ((crc & 1) ? 0xedb88320U : 0U);
    }
    return ~crc;
}

static bool size_ok(uint32_t size)
{
    return size >= UPDATE_CODE + 2 && size <= UPDATE_CAPACITY;
}

bool update_valid_image(const uint8_t *image, uint32_t size)
{
    if (!size_ok(size)) return false;
    uint32_t reset = word(image + 4);
    return word(image) == UPDATE_STACK && (reset & 1) &&
           reset >= UPDATE_BASE + UPDATE_CODE + 1 && reset < UPDATE_BASE + size &&
           !memcmp(image + 0x200, UPDATE_MARKER, 16);
}

bool update_boot_request(const uint8_t r[32], const uint8_t uid[12])
{
    return !memcmp(r + 28, "UPD1", 4) && !memcmp(r, "BOOT", 4) &&
           word(r + 4) && !word(r + 8) && !memcmp(r + 12, uid, 12);
}

static unsigned begin(drive_update_t *s, uint32_t session, uint32_t size,
                      uint32_t crc, uint32_t *detail)
{
    if (!size_ok(size)) return SIZE;
    if (session != s->session) {
        s->session = session;
        s->size = size;
        s->crc = crc;
        s->received = 0;
        s->done = false;
    } else if (s->size != size || s->crc != crc) {
        return SESSION;
    }
    *detail = s->received;
    return OK;
}

static unsigned data(drive_update_t *s, uint32_t offset, const uint8_t *bytes)
{
    if (offset > s->received || offset >= s->size || (offset & 15)) return OFFSET;
    uint32_t n = s->size - offset;
    if (n > 16) n = 16;
    for (unsigned i = n; i < 16; ++i)
        if (bytes[i] != 0xff) return OFFSET;
    if (offset < s->received)
        return memcmp(s->image + offset, bytes, 16) ? OFFSET : OK;
    memcpy(s->image + offset, bytes, 16);
    s->received += n;
    return OK;
}

static unsigned finish(drive_update_t *s, uint32_t size,
                       update_install_fn install, uint32_t *detail)
{
    if (size != s->size || s->received != size) return SIZE;
    *detail = s->done ? s->crc : update_crc(s->image, size);
    if (*detail != s->crc) return CRC;
    if (!update_valid_image(s->image, size)) return IMAGE;
    if (!s->done) s->done = install(s->image, size, s->crc);
    return s->done ? OK : FLASH_FAILED;
}

update_action_t update_request(drive_update_t *s, const uint8_t r[32],
                               const uint8_t uid[12], bool hardware_ok,
                               update_install_fn install, uint8_t reply[32])
{
    uint32_t session = word(r + 4), arg = word(r + 8), detail = 0;
    if (!session || memcmp(r + 28, "UPD1", 4)) return UPDATE_IGNORE;
    uint32_t result = OK;
    if (!hardware_ok) result = HARDWARE;
    else if (!memcmp(r, "INFO", 4)) detail = 1;
    else if (!memcmp(r, "BEGN", 4))
        result = memcmp(r + 12, uid, 12) ? WRONG_UID :
                 begin(s, session, arg, word(r + 24), &detail);
    else if (s->session != session) result = SESSION;
    else if (!memcmp(r, "DATA", 4)) {
        result = data(s, arg, r + 12);
        detail = s->received;
    } else if (!memcmp(r, "DONE", 4))
        result = finish(s, arg, install, &detail);
    else if (!memcmp(r, "RUN!", 4) && s->done && arg == s->size &&
             !memcmp(r + 12, uid, 12)) return UPDATE_RUN;
    else return UPDATE_IGNORE;

    memcpy(reply, "UPA1", 4);
    memcpy(reply + 4, r + 4, 4);
    memcpy(reply + 8, r, 4);
    memcpy(reply + 12, &result, 4);  /* Cortex-M4 is little-endian. */
    memcpy(reply + 16, &detail, 4);
    memcpy(reply + 20, uid, 12);
    return UPDATE_REPLY;
}
