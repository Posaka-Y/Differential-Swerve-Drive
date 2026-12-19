# Order is U1M1, U1M2, U2M1, U2M2, U3M1, U3M2. No drive-polarity flip.
# Current is nominal C620 motor current, NOT battery supply current.
std_msgs/Header header
uint64 central_time_us
uint64[3] unit_rx_us
uint32[3] unit_ms
uint32[3] applied_seq
int16[6] command_raw
int16[6] feedback_raw
float32[6] command_a
float32[6] feedback_a
uint8[6] feedback_age_ms
bool[6] feedback_valid
bool[3] unit_fresh
bool[3] output_permitted
