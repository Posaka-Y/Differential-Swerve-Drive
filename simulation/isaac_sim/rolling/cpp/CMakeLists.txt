cmake_minimum_required(VERSION 3.16)
project(rolling_route_fast LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_package(Threads REQUIRED)

add_library(rolling_route_fast SHARED
    route_search.cpp
)
target_include_directories(rolling_route_fast PUBLIC
    "${CMAKE_CURRENT_SOURCE_DIR}"
)
target_compile_options(rolling_route_fast PRIVATE
    -O3 -fno-math-errno -Wall -Wextra -Wpedantic
)
target_link_libraries(rolling_route_fast PRIVATE Threads::Threads m)

add_executable(rolling_route_sil_bench
    async_sil_bench.cpp
)
target_link_libraries(rolling_route_sil_bench PRIVATE rolling_route_fast Threads::Threads m)
target_compile_options(rolling_route_sil_bench PRIVATE
    -O3 -Wall -Wextra -Wpedantic
)
