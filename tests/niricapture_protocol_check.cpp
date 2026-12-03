#include "shared/protocol.hpp"
#include <fstream>
#include <iterator>

int main(int argc, char** argv) {
    if (argc != 2)
        return 2;
    std::ifstream file(argv[1]);
    if (!file)
        return 2;
    const std::string json{std::istreambuf_iterator<char>(file), std::istreambuf_iterator<char>()};
    const auto session = hyprcapture::decodeSessionJson(json);
    if (!session || !session->regionCaptureAvailable || !session->windows.empty() || session->monitors.empty() ||
        (session->defaults.mode == hyprcapture::CaptureMode::Region && !session->defaults.inPlaceEditToolbar))
        return 1;
    for (const auto& monitor : session->monitors) {
        if (monitor.artifactPath.empty() || monitor.artifactWidth < 1 || monitor.artifactHeight < 1)
            return 1;
    }
}
