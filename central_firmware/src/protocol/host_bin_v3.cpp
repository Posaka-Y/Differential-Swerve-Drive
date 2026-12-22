#include "protocol/host_bin_v3.h"

namespace dsd { namespace host {
uint16_t crc16(const uint8_t *data, size_t size)
{
    uint16_t crc = 0xffff;
    while (size--) {
        crc ^= uint16_t(*data++) << 8;
        for (int i = 0; i < 8; ++i)
            crc = (crc << 1) ^ ((crc & 0x8000) ? 0x1021 : 0);
    }
    return crc;
}

bool encode(Type type, uint16_t seq, const void *payload, size_t length, Frame &out, uint16_t flags)
{
    out.size = 0;
    if (length > MaxPayload || (length && !payload)) return false;
    const Header header{3, type, seq, uint16_t(length), flags};
    uint8_t raw[MaxFrame-2];
    memcpy(raw, &header, sizeof(header));
    if (length) memcpy(raw + sizeof(header), payload, length);
    length += sizeof(header);
    const auto crc = crc16(raw, length);
    memcpy(raw + length, &crc, sizeof(crc));
    // Raw packets are shorter than a full 254-byte COBS block.
    size_t code = 0, n = 1;
    for (size_t i = 0; i < length+2; ++i) {
        if (raw[i]) out.bytes[n++] = raw[i];
        else {
            out.bytes[code] = n-code;
            code = n++;
        }
    }
    out.bytes[code] = n-code;
    out.bytes[n++] = 0;
    out.size = n;
    return true;
}

bool Decoder::push(uint8_t byte, Packet &out)
{
    if (byte) {
        if (used_ < sizeof(buffer_)) buffer_[used_++] = byte;
        else if (used_ == sizeof(buffer_)) { ++used_; ++oversize; ++drops; }
        return false;
    }
    const size_t n = used_;
    used_ = 0;
    if (!n || n > sizeof(buffer_)) return false;
    ++drops;
    // Decode in place, replacing each code after the first with a zero.
    for (size_t i = 0; i < n;) {
        const size_t next = i + buffer_[i];
        if (next > n) return false;
        buffer_[i] = 0;
        i = next;
    }
    Header h;
    if (n < sizeof(h)+3) return false;
    memcpy(&h, buffer_+1, sizeof(h));
    if (h.version != 3 || n != sizeof(h)+h.length+3) return false;
    uint16_t crc;
    memcpy(&crc, buffer_+n-2, 2);
    if (crc16(buffer_+1, n-3) != crc) { ++bad_crc; return false; }
    --drops;
    out.header = h;
    memcpy(out.data, buffer_+1+sizeof(h), h.length);
    return true;
}
} }
