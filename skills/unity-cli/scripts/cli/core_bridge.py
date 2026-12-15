"""Dynamic bridge to csharpconsole_core from an installed Unity package."""

import errno
import inspect
import json
import math
import os
import sys
import time
from pathlib import Path

from cli import PACKAGE_NAME, DEFAULT_EDITOR_PORT, load_pkg_path, save_pkg_path

CORE_RELATIVE = Path("Editor/ExternalTool~/console-client")
_RETRY_DELAY_S = 1
_COMMAND_EXIT_CODES = {
    "compile_error": 1,
    "runtime_error": 2,
    "system_error": 3,
    "validation_error": 1,
}


def _is_connection_refused(error):
    """Return True only when a request clearly failed before connecting.

    Timeouts and resets can occur after Unity has applied a mutation. Retrying
    either would risk applying one command or an entire batch twice.
    """
    pending = [error]
    seen = set()
    refused_codes = {errno.ECONNREFUSED, 10061}

    def is_refused_code(value):
        return (
            isinstance(value, int)
            and not isinstance(value, bool)
            and value in refused_codes
        )

    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))

        if isinstance(current, ConnectionRefusedError):
            return True
        if is_refused_code(getattr(current, "errno", None)):
            return True
        if is_refused_code(getattr(current, "winerror", None)):
            return True

        cause = getattr(current, "__cause__", None)
        reason = getattr(current, "reason", None)
        context = getattr(current, "__context__", None)
        if isinstance(cause, BaseException):
            pending.append(cause)
        elif isinstance(reason, BaseException):
            pending.append(reason)
        elif (
            not getattr(current, "__suppress_context__", False)
            and isinstance(context, BaseException)
        ):
            pending.append(context)

    return False


def _find_pkg_dir(project_root):
    """Locate the package root directory. Returns (pkg_dir, core_path) or (None, None)."""
    root = Path(project_root)

    # 1. manifest.json file: entry
    try:
        deps = json.loads((root / "Packages" / "manifest.json").read_text("utf-8")).get("dependencies", {})
    except (json.JSONDecodeError, OSError):
        deps = {}
    value = deps.get(PACKAGE_NAME, "")
    if value.startswith("file:"):
        # file: paths are relative to the Packages/ folder (where manifest.json lives)
        pkg_dir = (root / "Packages" / value[len("file:"):]).resolve()
        candidate = pkg_dir / CORE_RELATIVE
        if (candidate / "csharpconsole_core").is_dir():
            return pkg_dir, candidate

    # 2. Unity package cache (git-installed packages)
    cache_dir = root / "Library" / "PackageCache"
    if cache_dir.is_dir():
        for d in cache_dir.iterdir():
            if d.name == PACKAGE_NAME or d.name.startswith(PACKAGE_NAME + "@"):
                candidate = d / CORE_RELATIVE
                if (candidate / "csharpconsole_core").is_dir():
                    return d, candidate

    return None, None


def find_package_dir(project_root, agent_root=None):
    """Return the package root directory, or None."""
    if agent_root:
        cached_pkg = load_pkg_path(agent_root)
        if cached_pkg and (cached_pkg / CORE_RELATIVE / "csharpconsole_core").is_dir():
            return cached_pkg
    pkg_dir, _ = _find_pkg_dir(project_root)
    if pkg_dir:
        if agent_root:
            save_pkg_path(agent_root, pkg_dir)
        return pkg_dir
    return None


def resolve(project_root, agent_root=None):
    """Find the csharpconsole_core directory. Returns Path or raises FileNotFoundError."""
    pkg_dir = find_package_dir(project_root, agent_root)
    if pkg_dir:
        return pkg_dir / CORE_RELATIVE
    raise FileNotFoundError(
        f"csharpconsole_core not found in {project_root}. Run 'cs setup' first."
    )


def is_available(project_root, agent_root=None):
    return find_package_dir(project_root, agent_root) is not None


def _ensure_path(core_path):
    """Add core_path and its site-packages to sys.path if needed."""
    s = str(core_path)
    if s not in sys.path:
        sys.path.insert(0, s)
    sp = os.path.join(s, "site-packages")
    if os.path.isdir(sp) and sp not in sys.path:
        sys.path.insert(0, sp)


def _transport_failure_types(transport_http):
    """Return the exception types that mean a request failed in transport."""
    # The urllib-based core raises TransportError for every transport failure
    # (connection refused, timeout, non-2xx). Older requests-based cores raised
    # OSError subclasses instead. Catch both so the domain-reload retry survives
    # whichever core version is resolved; fall back to OSError only against a
    # core that predates TransportError.
    transport_error = getattr(transport_http, "TransportError", None)
    return (OSError, transport_error) if transport_error is not None else (OSError,)


def _make_post_binary_with_retry(transport_http):
    """Wrap post_binary so one refused connection is retried.

    Registering a compile set is when a domain reload is most likely, and a
    refused connection means the bytes never reached the editor."""
    transport_failures = _transport_failure_types(transport_http)

    def _post_binary(url, body, timeout):
        try:
            return transport_http.post_binary(url, body, timeout)
        except transport_failures as error:
            if not _is_connection_refused(error):
                raise
            time.sleep(_RETRY_DELAY_S)
            return transport_http.post_binary(url, body, timeout)

    return _post_binary


def _make_post_with_retry(transport_http, state, default_timeout, base_url=None):
    """Create a POST function that retries one refused connection.

    *base_url* names the service each call is addressed to; without it the
    core's own mode-based choice applies."""
    transport_failures = _transport_failure_types(transport_http)

    def _post(endpoint, payload, timeout=None):
        t = timeout if timeout is not None else default_timeout
        url_base = base_url() if base_url is not None else state.current_server_base_url()
        try:
            return transport_http.post_json(url_base, endpoint, payload, t)
        except transport_failures as error:
            if not _is_connection_refused(error):
                raise
            time.sleep(_RETRY_DELAY_S)
            return transport_http.post_json(url_base, endpoint, payload, t)

    return _post


def _prepared_command_parts(prepared):
    """Return canonical id, wire route, and args from one preflight result."""
    if not isinstance(prepared, dict) or set(prepared) != {
        "id",
        "partition",
        "wire",
        "args",
    }:
        raise ValueError("expected a canonical prepared command")
    command_id = prepared["id"]
    partition = prepared["partition"]
    wire = prepared["wire"]
    args = prepared["args"]
    if not isinstance(command_id, str) or not command_id:
        raise ValueError("prepared command id must be a non-empty string")
    if partition not in {"builtin", "custom"}:
        raise ValueError("prepared command partition must be builtin or custom")
    if not isinstance(wire, dict) or set(wire) != {
        "commandNamespace",
        "action",
    }:
        raise ValueError("prepared command wire must contain exact route fields")
    namespace = wire["commandNamespace"]
    action = wire["action"]
    if not isinstance(namespace, str) or not isinstance(action, str):
        raise ValueError("prepared command wire route must use strings")
    if not isinstance(args, dict):
        raise ValueError("prepared command args must be an object")
    return command_id, namespace, action, args


def _keep_json_constant(value):
    """Keep a non-finite literal as text so the result stays readable JSON.

    Unity serializes float.NaN and float.Infinity as bare JSON constants, and a
    corrupted Transform is exactly the state worth inspecting. Dropping the
    whole result would hide it; re-emitting the raw constant would produce
    output the agent cannot parse.
    """
    return value


def _parse_json_float(value):
    """Keep a literal that overflows a double as its own text.

    Only parse_constant sees Unity's bare non-finite tokens, so anything
    reaching here is a real numeric literal and must not be relabelled as one
    of them.
    """
    parsed = float(value)
    return parsed if math.isfinite(parsed) else value


def _unique_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON field {key!r}")
        result[key] = value
    return result


def _load_json_strict(raw, label):
    if not isinstance(raw, str):
        raise ValueError(f"Invalid {label}: expected a JSON string")
    try:
        return json.loads(
            raw,
            object_pairs_hook=_unique_json_object,
            parse_constant=_keep_json_constant,
            parse_float=_parse_json_float,
        )
    except (json.JSONDecodeError, ValueError, OverflowError) as exc:
        raise ValueError(f"Invalid {label}: {exc}") from exc


def _validate_status_type(ok, result_type, label):
    if ok:
        if result_type != "ok":
            raise ValueError(f"Invalid {label} type for successful status")
        return
    if not result_type or result_type == "ok":
        raise ValueError(f"Invalid {label} type for failed status")


def _validate_envelope(envelope, label):
    if not isinstance(envelope, dict):
        raise ValueError(f"Invalid {label}: expected an object")
    if not isinstance(envelope.get("ok"), bool):
        raise ValueError(f"Invalid {label} status")
    for field in ("stage", "type", "summary", "sessionId", "dataJson"):
        if not isinstance(envelope.get(field), str):
            raise ValueError(f"Invalid {label} field {field}")
    if envelope["stage"] != "command":
        raise ValueError(f"Invalid {label} stage")
    _validate_status_type(envelope["ok"], envelope["type"], label)


def _validate_result_json(raw, ok, label):
    if not isinstance(raw, str):
        raise ValueError(f"Invalid {label}: expected a string")
    if not raw.strip():
        if ok:
            raise ValueError(f"Invalid {label}: successful result is empty")
        return {}
    return _load_json_strict(raw, label)


def _validate_batch_result_item(item, index):
    label = f"batch result item {index}"
    if not isinstance(item, dict):
        raise ValueError(f"Invalid {label}: expected an object")
    if not isinstance(item.get("ok"), bool):
        raise ValueError(f"Invalid {label} status")
    for field in (
        "type",
        "summary",
        "commandNamespace",
        "action",
        "sessionId",
        "resultJson",
    ):
        if not isinstance(item.get(field), str):
            raise ValueError(f"Invalid {label} field {field}")
    _validate_status_type(item["ok"], item["type"], label)
    return _validate_result_json(
        item["resultJson"],
        item["ok"],
        f"{label} resultJson",
    )


def _routed_echo(echo, ok):
    """Return True when the echoed route must match the request.

    The package clears every route field when it answers without an invocation,
    which it can only legitimately do on a failure.
    """
    if ok:
        return True
    return any(echo.get(field) for field in ("commandNamespace", "action"))


def _parse_command_http_response_strict(
    delegate,
    raw,
    session_id,
    mode,
    run_id,
    duration_ms,
    *,
    expected_namespace,
    expected_action,
    expected_session_id,
):
    """Validate the raw package envelope before its permissive parser runs."""
    envelope = _load_json_strict(raw, "command response")
    _validate_envelope(envelope, "command response")
    data = _load_json_strict(envelope["dataJson"], "command dataJson")
    if not isinstance(data, dict):
        raise ValueError("Invalid command dataJson: expected an object")
    command = data.get("command")
    if not isinstance(command, dict):
        raise ValueError("Invalid command dataJson field command")
    for field in ("commandNamespace", "action", "sessionId"):
        if not isinstance(command.get(field), str):
            raise ValueError(f"Invalid command route field {field}")
    # A failed response may carry no route at all: the package answers with an
    # empty invocation when it could not parse the request into a command. That
    # answer holds the only diagnostic there is, so let it through rather than
    # replacing it with a route complaint.
    if _routed_echo(command, envelope["ok"]):
        if (
            command["commandNamespace"] != expected_namespace
            or command["action"] != expected_action
        ):
            raise ValueError(
                "Command response wire route did not match the request"
            )
        if (
            command["sessionId"] != expected_session_id
            or envelope["sessionId"] != expected_session_id
        ):
            raise ValueError("Command response session did not match the request")
    _validate_result_json(
        data.get("resultJson"),
        envelope["ok"],
        "command resultJson",
    )
    return delegate(
        raw,
        session_id=session_id,
        mode=mode,
        run_id=run_id,
        duration_ms=duration_ms,
    )


def _protocol_error(result, command_id, summary):
    normalized = dict(result) if isinstance(result, dict) else {}
    normalized.update(
        {
            "ok": False,
            "stage": "command",
            "type": "system_error",
            "exitCode": 3,
            "summary": summary,
            "id": command_id,
            "data": {},
        }
    )
    return normalized


def _normalize_command_result(result, command_id, namespace, action):
    """Attach a canonical id only after validating the parsed command result."""
    if not isinstance(result, dict):
        return _protocol_error(result, command_id, "Invalid command response")

    ok = result.get("ok")
    exit_code = result.get("exitCode")
    result_type = result.get("type")
    if (
        not isinstance(ok, bool)
        or not isinstance(exit_code, int)
        or isinstance(exit_code, bool)
        or not isinstance(result_type, str)
        or (
            "stage" in result
            and result.get("stage") != "command"
        )
    ):
        return _protocol_error(
            result,
            command_id,
            "Invalid command response status",
        )

    try:
        _validate_status_type(ok, result_type, "command response")
    except ValueError as exc:
        return _protocol_error(result, command_id, str(exc))
    expected_exit_code = (
        0
        if ok
        else _COMMAND_EXIT_CODES.get(result_type, 3)
    )
    if exit_code != expected_exit_code:
        return _protocol_error(
            result,
            command_id,
            "Invalid command response status",
        )

    data = result.get("data")
    if not isinstance(data, dict) or "resultJson" not in data:
        # The package client reports transport and parser failures as a valid
        # system_error without command data. Preserve those diagnostics.
        if not ok:
            normalized = dict(result)
            normalized["id"] = command_id
            normalized["data"] = data if isinstance(data, dict) else {}
            return normalized
        details = result.get("summary")
        suffix = f": {details}" if details else ""
        return _protocol_error(
            result,
            command_id,
            f"Invalid command response payload{suffix}",
        )

    echo = data.get("command")
    if not isinstance(echo, dict):
        return _protocol_error(
            result,
            command_id,
            "Command response is missing its wire route",
        )
    if _routed_echo(echo, ok) and (
        echo.get("commandNamespace") != namespace
        or echo.get("action") != action
    ):
        return _protocol_error(
            result,
            command_id,
            "Command response wire route did not match the prepared command",
        )

    normalized = dict(result)
    normalized["id"] = command_id
    decoded_result = data["resultJson"]
    if not ok and decoded_result == "":
        decoded_result = {}
    normalized["data"] = decoded_result
    return normalized


# A player reports the build it came from, and the editor refuses to compile for
# a build it has no compile-set decision for. The refusal says so in its first
# line; the package's own REPL client recognises the same prefix.
ALIGNMENT_REQUIRED_MARKER = "[REPL ALIGNMENT REQUIRED]"


def _with_alignment_guidance(result, state):
    """Append the follow-up command to an alignment refusal.

    The refusal names the build; what the service cannot know is how this caller
    reached the player, so spell that back out as a command that can be run.
    Runtime submissions only -- an editor submission is never refused this way,
    which is why this lives in exec's runtime branch."""
    if result.get("ok") or not (result.get("summary") or "").startswith(ALIGNMENT_REQUIRED_MARKER):
        return result
    # Spell out the editor as well as the player: a colleague's editor was
    # reached by an explicit --compile-ip, and re-detecting would quietly
    # register the decision with the local one, where it changes nothing.
    target = (f"--ip {state.runtime_ip} --port {state.runtime_port} "
              f"--compile-ip {state.compile_ip} --compile-port {state.compile_port}")
    guidance = (
        "Ask the user for this build's compile-set ZIP (CSharpConsoleCompileSet.zip "
        "by default). It is exported on the build machine beside the build output, "
        "unless Project Settings > C# Console changes its path or disables export. "
        "Ask whoever built it for the matching ZIP. If a candidate is already "
        "available, its build GUID can be checked before asking for a decision. A file path "
        "and a URL both work, and the editor rejects a zip naming a different build. "
        "Skipping alignment instead is the user's decision; do not make it on their "
        "behalf. Then run one of:\n"
        f"  cs compile-set <zip|URL> {target}\n"
        f"  cs compile-set --skip {target}\n"
        "The editor keeps the decision per build, so it is answered once. Until it is, "
        "runtime execution is unavailable; file inspection can provide supporting "
        "evidence but does not bypass this gate."
    )
    result["summary"] = f"{result['summary']}\n{guidance}"
    data = result.get("data")
    if isinstance(data, dict) and isinstance(data.get("text"), str):
        data["text"] = f"{data['text']}\n{guidance}"
    return result


# Missing members in a player may have been stripped. Keep this a diagnostic
# possibility: the same errors also result from a typo or a mismatched API.
_STRIPPING_SYMPTOMS = ("MethodNotFind ", "Could not load type 'System.Reflection.")
_STRIPPING_COMPILE_IDS = ("CS0117", "CS1061", "CS0308")


def _looks_stripped(text):
    """Whether a failed runtime submission reads like a member the build lacks."""
    if any(symptom in text for symptom in _STRIPPING_SYMPTOMS):
        return True
    return "Compile failed" in text and any(
        error_id in text for error_id in _STRIPPING_COMPILE_IDS
    )


def _with_stripping_guidance(result):
    """Suggest stripping as one cause of missing members in runtime submissions."""
    if result.get("ok"):
        return result
    summary = result.get("summary") or ""
    if summary.startswith(ALIGNMENT_REQUIRED_MARKER) or not _looks_stripped(summary):
        return result
    guidance = (
        "Check the member name and target type. This may also be managed code "
        "stripping: player builds can remove unused members. Use a retained API or "
        "rebuild with the required member preserved. For an existing non-public "
        "member, direct access normally avoids reflection because submissions disable "
        "accessibility checks; it cannot restore stripped code. See "
        "references/player.md."
    )
    result["summary"] = f"{summary}\n{guidance}"
    data = result.get("data")
    if isinstance(data, dict) and isinstance(data.get("text"), str):
        data["text"] = f"{data['text']}\n{guidance}"
    return result


def _supports_keyword(func, keyword):
    """Return True when *func* accepts *keyword* explicitly or via **kwargs."""
    try:
        parameters = inspect.signature(func).parameters
    except (TypeError, ValueError):
        return False
    parameter = parameters.get(keyword)
    if parameter is not None:
        return parameter.kind in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        )
    return any(
        item.kind == inspect.Parameter.VAR_KEYWORD
        for item in parameters.values()
    )


class ConsoleSession:
    """Pre-wired facade over csharpconsole_core. One-liner per command."""

    # Class-level defaults so a session assembled piecemeal -- as tests do when
    # they exercise one seam -- still answers the routing question.
    _state = None
    _answered_by_player = False
    _ephemeral = False

    def __init__(self, project_root, ip="127.0.0.1", port=DEFAULT_EDITOR_PORT, mode="editor", timeout=30,
                 agent_root=None, pkg_dir=None,
                 compile_ip=None, compile_port=None, session_id=None, ephemeral=False):
        core_path = (pkg_dir / CORE_RELATIVE) if pkg_dir else resolve(project_root, agent_root)
        _ensure_path(core_path)

        from csharpconsole_core import (
            client_base, command_protocol, config_base,
            output, response_parser, transport_http,
        )
        self._client = client_base
        self._cmd = command_protocol
        self._parser = response_parser
        self._output = output

        state = config_base.SharedConfigState()
        state.ip = ip
        state.port = port
        state.runtime_mode = mode == "runtime"
        if state.runtime_mode:
            # Runtime execution targets the player; compile/refresh/health
            # still go through the editor.
            state.runtime_ip = ip
            state.runtime_port = port
            state.compile_ip = compile_ip or "127.0.0.1"
            state.compile_port = compile_port or DEFAULT_EDITOR_PORT
        self._state = state

        self._session_id = client_base.generate_session_id(session_id)
        self._ephemeral = bool(ephemeral)
        self._timeout = timeout
        # csharpconsole_core sends every endpoint except execute to the compile
        # server, which is the editor. That is right for refresh and compiling,
        # but health and commands are about the process being addressed, so in
        # runtime mode they have to reach the player instead. Set per call.
        self._answered_by_player = False
        self._post = _make_post_with_retry(transport_http, state, timeout, self._base_url)
        self._mode_name = lambda: state.current_mode_name()
        # Placeholders required by csharpconsole_core API for persistent
        # using/define directives. Empty for CLI usage; the interactive REPL
        # populates these from DefaultUsing.cs / Defines.txt files.
        self._define = lambda: ""
        self._using = lambda: ""

    def exec(self, code, reset=False, ephemeral=False):
        # In runtime mode, the snippet must be compiled by the editor and
        # forwarded to the player — execute_runtime_request POSTs to the
        # "compile" endpoint with targetIP/targetPort. Without this branch
        # we'd POST to "editor" and silently run in the local editor.
        effective_ephemeral = bool((ephemeral or self._ephemeral) and not reset)
        if self._state.runtime_mode:
            request_fn = self._client.execute_runtime_request
            if effective_ephemeral and _supports_keyword(request_fn, "ephemeral"):
                result = request_fn(
                    self._post, self._parser.parse_text_http_response,
                    self._define, self._using,
                    self._state.runtime_ip, self._state.runtime_port,
                    self._state.runtime_dll_path,
                    code, self._session_id, reset,
                    ephemeral=True,
                )
            else:
                result = self._client.execute_runtime_request(
                    self._post, self._parser.parse_text_http_response,
                    self._define, self._using,
                    self._state.runtime_ip, self._state.runtime_port,
                    self._state.runtime_dll_path,
                    code, self._session_id, reset,
                )
            return _with_stripping_guidance(_with_alignment_guidance(result, self._state))
        request_fn = self._client.execute_editor_request
        if effective_ephemeral and _supports_keyword(request_fn, "ephemeral"):
            return request_fn(
                self._post, self._parser.parse_text_http_response,
                self._define, self._using, code, self._session_id, reset,
                ephemeral=True,
            )
        return self._client.execute_editor_request(
            self._post, self._parser.parse_text_http_response,
            self._define, self._using, code, self._session_id, reset,
        )

    def compile_set(self, source=None, skip=False):
        """Register the compile set for the player's build, or skip alignment for it.

        The zip goes to the editor, which keys the decision by the build the
        player reports, so it is made once per build rather than once per
        caller. Reading the zip is ours -- request_compile_set only sees bytes."""
        from csharpconsole_core import runtime_artifacts_base, transport_http
        from csharpconsole_core.models import make_result, new_run_id

        zip_bytes = None
        if not skip:
            start = time.time()
            run_id = new_run_id()

            def failed(result_type, exit_code, summary):
                return make_result(
                    False, "bootstrap", result_type, exit_code, summary, "",
                    self._mode_name(), run_id, (time.time() - start) * 1000,
                )

            try:
                zip_bytes = runtime_artifacts_base.read_compile_set(
                    source,
                    lambda url: transport_http.get_bytes(
                        url, self._client.TIMEOUT_ZIP_TRANSFER,
                    ),
                )
            except FileNotFoundError as e:
                # A zip that isn't where the caller said is the caller's error,
                # not the service's.
                return failed("validation_error", 1, str(e))
            except Exception as e:
                return failed("system_error", 3, f"Compile set could not be read: {e}")

        result = self._client.request_compile_set(
            _make_post_binary_with_retry(transport_http),
            self._parser.parse_compile_set_http_response,
            self._state.current_server_base_url(),
            self._state.runtime_ip,
            self._state.runtime_port,
            zip_bytes,
        )
        # Said here rather than by the caller: only a result that came back
        # from the POST can mean "this editor has no such endpoint". A 404
        # while downloading the zip is the URL's, and returned above. Match
        # the transport's own "HTTP 404 <reason>" so a build GUID that happens
        # to contain those digits is not read as a missing endpoint.
        if not result.get("ok") and "HTTP 404" in (result.get("summary") or ""):
            result["summary"] += ("\nThis editor's package has no /compile-set endpoint; "
                                  "align it with 'cs setup --update'.")
        return result

    # Registry discovery stays with the editor even in runtime mode. A player
    # registers a subset, and the per-project cache is keyed by project alone,
    # so answering these from the player would overwrite the editor's contracts
    # with a shorter list and make later preflight reject valid commands.
    EDITOR_OWNED_COMMANDS = frozenset({"command/list", "command/registry.snapshot"})

    def _request_command(self, namespace, action, args=None):
        # Preflight has already refused anything marked editor-only in runtime
        # mode, so whatever reaches here is answerable by the player.
        self._answered_by_player = bool(
            self._state is not None
            and self._state.runtime_mode
            and f"{namespace}/{action}" not in self.EDITOR_OWNED_COMMANDS
        )

        def parse_strict(raw, session_id, mode, run_id, duration_ms):
            return _parse_command_http_response_strict(
                self._parser.parse_command_http_response,
                raw,
                session_id,
                mode,
                run_id,
                duration_ms,
                expected_namespace=namespace,
                expected_action=action,
                expected_session_id=self._session_id,
            )

        try:
            return self._cmd.request_command(
                self._post, parse_strict,
                self._mode_name, namespace, action, self._session_id, args,
                timeout_seconds=self._timeout,
            )
        finally:
            self._answered_by_player = False

    def command(self, prepared):
        """Execute one preflighted canonical command."""
        command_id, namespace, action, args = _prepared_command_parts(prepared)
        result = self._request_command(namespace, action, args)
        return _normalize_command_result(
            result,
            command_id,
            namespace,
            action,
        )

    def _base_url(self):
        if self._answered_by_player:
            return f"http://{self._state.runtime_ip}:{self._state.runtime_port}/CSharpConsole"
        return self._state.current_server_base_url()

    def health(self):
        # "Is the service I am addressing alive?" -- in runtime mode that is the
        # player, not the editor. Reporting the editor's health here would call
        # a dead player healthy.
        self._answered_by_player = bool(self._state is not None and self._state.runtime_mode)
        try:
            return self._client.request_health(
                self._post, self._parser.parse_health_http_response, self._mode_name,
            )
        finally:
            self._answered_by_player = False

    def refresh(self, exit_playmode=False, changed_files=None):
        payload = {}
        if exit_playmode:
            payload["exitPlayModeIfNeeded"] = True
        if changed_files:
            payload["changedFiles"] = changed_files

        if not payload:
            return self._client.request_refresh(
                self._post, self._parser.parse_refresh_http_response, self._mode_name,
            )

        from csharpconsole_core.models import make_result, new_run_id
        start = time.time()
        run_id = new_run_id()
        try:
            raw = self._post("refresh", payload)
            return self._parser.parse_refresh_http_response(
                raw, self._mode_name(), run_id, (time.time() - start) * 1000,
            )
        except Exception as e:
            return make_result(
                False, "bootstrap", "system_error", 3,
                f"Refresh request failed: {e}", "",
                self._mode_name(), run_id, (time.time() - start) * 1000,
            )

    def request_wire_command(self, namespace, action, args=None):
        """Dispatch one CLI-internal builtin command without agent preflight.

        Only for invocations the CLI itself constructs against known package
        contracts (e.g. the cs test poll loop); agent-supplied requests must
        keep going through command()/batch() preflight.
        """
        return self._request_command(namespace, action, args)

    def registry_snapshot(self, if_generation=None):
        """Fetch the package-owned registry snapshot, conditional on a token."""
        if if_generation is None:
            return self._request_command("command", "registry.snapshot")
        if not isinstance(if_generation, str) or not if_generation:
            raise ValueError(
                "registry snapshot ifGeneration must be a non-empty string"
            )
        return self._request_command(
            "command",
            "registry.snapshot",
            {"ifGeneration": if_generation},
        )

    def batch(self, prepared_commands, stop_on_error=False):
        """Execute preflighted canonical commands in one HTTP roundtrip."""
        from csharpconsole_core.models import make_result, new_run_id

        start = time.time()
        run_id = new_run_id()

        def failure(summary, result_type="validation_error", exit_code=1):
            return make_result(
                False,
                "command",
                result_type,
                exit_code,
                summary,
                "",
                self._mode_name(),
                run_id,
                (time.time() - start) * 1000,
            )

        if not isinstance(prepared_commands, list) or not prepared_commands:
            return failure("Expected a non-empty array of prepared commands")
        if not isinstance(stop_on_error, bool):
            return failure("stop_on_error must be a boolean")

        canonical = []
        items = []
        try:
            for prepared in prepared_commands:
                command_id, namespace, action, args = (
                    _prepared_command_parts(prepared)
                )
                canonical.append((command_id, namespace, action))
                items.append(
                    {
                        "commandNamespace": namespace,
                        "action": action,
                        "sessionId": self._session_id,
                        "argsJson": json.dumps(
                            args,
                            ensure_ascii=False,
                            allow_nan=False,
                        ),
                    }
                )
        except ValueError as exc:
            return failure(f"Invalid prepared batch command: {exc}")

        # A batch is one roundtrip, so the whole of it is answered by whichever
        # process it is sent to. The registry-owning commands cannot be split
        # out of it, and answering them from a player would report its shorter
        # list under the same command id that the editor answers differently.
        if self._state is not None and self._state.runtime_mode:
            editor_owned = [
                command_id
                for command_id, namespace, action in canonical
                if f"{namespace}/{action}" in self.EDITOR_OWNED_COMMANDS
            ]
            if editor_owned:
                return failure(
                    f"{', '.join(editor_owned)} is answered by the editor, which owns "
                    "the registry, so it cannot travel in a runtime-mode batch. "
                    "Request it separately without --mode runtime."
                )

        payload = {"commands": items, "stopOnError": stop_on_error}
        # Same rule as _request_command: in runtime mode the player answers.
        # Without this the batch would go to the compile server -- the editor --
        # and silently run against the wrong process.
        self._answered_by_player = bool(
            self._state is not None and self._state.runtime_mode
        )
        try:
            try:
                raw = self._post("batch", payload)
            finally:
                self._answered_by_player = False
            envelope = _load_json_strict(raw, "batch response")
            _validate_envelope(envelope, "batch envelope")
            if envelope["sessionId"]:
                raise ValueError("Invalid batch envelope session")
            if not envelope["ok"] and envelope["type"] != "system_error":
                raise ValueError(
                    "Invalid batch envelope type for failed status"
                )

            data = _load_json_strict(
                envelope["dataJson"],
                "batch dataJson",
            )
            if not isinstance(data, dict):
                raise ValueError(
                    "Invalid batch dataJson: expected an object"
                )
            if not isinstance(data.get("ok"), bool):
                raise ValueError("Invalid batch data status")
            if data["ok"] != envelope["ok"]:
                raise ValueError(
                    "Inconsistent batch envelope and data status"
                )
            results_list = _load_json_strict(
                data.get("resultsJson"),
                "batch resultsJson",
            )
            if not isinstance(results_list, list):
                raise ValueError(
                    "Invalid batch resultsJson: expected an array"
                )
            decoded_results = [
                _validate_batch_result_item(item, index)
                for index, item in enumerate(results_list)
            ]

            counts = {
                name: data.get(name)
                for name in ("total", "succeeded", "failed")
            }
            if any(
                not isinstance(value, int)
                or isinstance(value, bool)
                or value < 0
                for value in counts.values()
            ):
                raise ValueError("Invalid batch result counts")
            total = counts["total"]
            succeeded = counts["succeeded"]
            failed = counts["failed"]

            # The package uses a single route-less result for errors raised
            # before any requested command can be associated with the failure.
            if (
                total == 0
                and succeeded == 0
                and failed == 1
                and envelope["ok"] is False
                and data["ok"] is False
                and len(results_list) == 1
                and results_list[0]["ok"] is False
                and results_list[0]["type"] == "system_error"
                and not results_list[0]["commandNamespace"]
                and not results_list[0]["action"]
                and not results_list[0]["sessionId"]
                and not results_list[0]["resultJson"]
            ):
                request_error = results_list[0]
                return make_result(
                    False,
                    "command",
                    "system_error",
                    3,
                    request_error["summary"]
                    or envelope["summary"]
                    or "Batch request failed",
                    "",
                    self._mode_name(),
                    run_id,
                    (time.time() - start) * 1000,
                    {
                        "total": 0,
                        "succeeded": 0,
                        "failed": 1,
                        "results": [
                            {
                                "ok": False,
                                "type": "system_error",
                                "summary": request_error["summary"],
                                "sessionId": "",
                                "data": {},
                            }
                        ],
                    },
                )

            if (
                succeeded + failed != total
                or total != len(results_list)
                or total > len(canonical)
                or (not stop_on_error and total != len(canonical))
                or (
                    stop_on_error
                    and total < len(canonical)
                    and failed == 0
                )
            ):
                raise ValueError("Inconsistent batch response counts")

            normalized_results = []
            for index, item in enumerate(results_list):
                command_id, namespace, action = canonical[index]
                if (
                    item["commandNamespace"] != namespace
                    or item["action"] != action
                ):
                    raise ValueError(
                        f"Batch result item {index} wire route mismatch"
                    )
                if item["sessionId"] != self._session_id:
                    raise ValueError(
                        f"Batch result item {index} session mismatch"
                    )
                normalized_results.append(
                    {
                        "index": index,
                        "id": command_id,
                        "ok": item["ok"],
                        "type": item["type"],
                        "summary": item["summary"],
                        "sessionId": item["sessionId"],
                        "data": decoded_results[index],
                    }
                )

            actual_succeeded = sum(
                1 for item in normalized_results if item["ok"]
            )
            if (
                actual_succeeded != succeeded
                or total - actual_succeeded != failed
            ):
                raise ValueError(
                    "Inconsistent batch item status counts"
                )
            if (
                stop_on_error
                and failed
                and (
                    failed != 1
                    or not normalized_results
                    or normalized_results[-1]["ok"]
                    or any(
                        not item["ok"]
                        for item in normalized_results[:-1]
                    )
                )
            ):
                raise ValueError("Invalid stopOnError result sequence")

            ok = envelope["ok"]
            if ok != (failed == 0):
                raise ValueError("Inconsistent batch response status")
            return make_result(
                ok,
                "command",
                "" if ok else "system_error",
                0 if ok else 3,
                envelope.get("summary")
                or f"Batch: {succeeded}/{total} succeeded",
                "",
                self._mode_name(),
                run_id,
                (time.time() - start) * 1000,
                {
                    "total": total,
                    "succeeded": succeeded,
                    "failed": failed,
                    "results": normalized_results,
                },
            )
        except ValueError as exc:
            return failure(str(exc), "system_error", 3)
        except Exception as exc:
            return failure(
                f"Batch request failed: {exc}",
                "system_error",
                3,
            )

    def _print_text(self, result):
        data = result.get("data")
        if isinstance(data, dict):
            text = data.get("text") or result.get("summary", "")
        elif "data" in result:
            text = json.dumps(data, ensure_ascii=False)
        else:
            text = result.get("summary", "")
        text = text.replace("\\n", "\n").replace("\\t", "\t")
        if result.get("ok"):
            print(text) if text else None
        else:
            print(text, file=__import__("sys").stderr)

    def emit(self, result):
        self._output.emit_result(result, as_json=False, print_text=self._print_text)
