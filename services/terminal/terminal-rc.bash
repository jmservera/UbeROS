if [ -f /etc/bash.bashrc ]; then
    source /etc/bash.bashrc
fi
if [ -f "${HOME}/.bashrc" ]; then
    source "${HOME}/.bashrc"
fi

if [ -z "${ROS_DISTRO:-}" ] || ! source "/opt/ros/${ROS_DISTRO}/setup.bash"; then
    echo "ERROR: failed to load the ROS environment for ${ROS_DISTRO:-<unset>}" >&2
    return 1
fi

case "${UBEROS_TERMINAL_ENV:-}" in
    ros)
        if [ -f /ros_ws/install/setup.bash ] && ! source /ros_ws/install/setup.bash; then
            echo "ERROR: failed to load the ROS workspace overlay" >&2
            return 1
        fi
        ;;
    gazebo)
        if [ -f /opt/uberos-bridge/setup.bash ] && ! source /opt/uberos-bridge/setup.bash; then
            echo "ERROR: failed to load the Gazebo bridge overlay" >&2
            return 1
        fi
        ;;
    turtlesim) ;;
    *)
        echo "ERROR: unknown terminal environment: ${UBEROS_TERMINAL_ENV:-<unset>}" >&2
        return 1
        ;;
esac
