local wezterm = require("wezterm")

local nerdfonts = wezterm.nerdfonts
local F = dofile(wezterm.home_dir .. "/.config/wezterm/functions.lua")
local wezterm_vim = dofile(wezterm.home_dir .. "/.config/wezterm/wezterm_vim.lua")

local M = {}

local function resolve_scheme_colors(config)
	local custom_schemes = config.color_schemes or {}
	return custom_schemes[config.color_scheme] or wezterm.get_builtin_color_schemes()[config.color_scheme] or {}
end

local function normalize_process_name(process)
	if not process or process == "" then
		return nil
	end

	local name = string.match(process, "^%S+")
	name = F.basename(name)
	name = string.lower(name)
	name = string.gsub(name, "%.exe$", "")

	return name
end

local function process_name_from_pane(pane)
	local program = pane.user_vars and pane.user_vars.WEZTERM_PROG or nil

	if program and program ~= "" then
		return normalize_process_name(program)
	end

	local ok, foreground = pcall(function()
		return pane:get_foreground_process_name()
	end)

	if ok and foreground and foreground ~= "" then
		return normalize_process_name(foreground)
	end

	return nil
end

local function pane_has_ssh_connection(pane)
	local process = process_name_from_pane(pane)
	if process == "ssh" or process == "mosh" or process == "mosh-client" then
		return true
	end

	local title = string.lower(pane.title or "")
	if title:match("(^|%s)ssh(%s|$)") or title:match("mosh") then
		return true
	end

	return false
end

local function tab_bar_background(colors)
	local opacity = wezterm.GLOBAL.window_background_opacity or 1.0

	if wezterm.GLOBAL.solid_background_mode then
		return F.hex_to_rgba(colors.background or "#1e2030", opacity)
	end

	return "rgba(0, 0, 0, 0)"
end

-- The WSL console can drop image escapes. Paint only the reserved cells of the
-- initial welcome screen, directly in WezTerm, after the console has drawn it.
local function png_base64(data)
	local abc = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
	local function letter(n)
		local k = math.floor(n) % 64 + 1
		return abc:sub(k, k)
	end
	local out = {}
	for i = 1, #data, 3 do
		local a, b, c = data:byte(i, i + 2)
		local v = a * 65536 + (b or 0) * 256 + (c or 0)
		out[#out + 1] = letter(v / 262144) .. letter(v / 4096)
			.. (b and letter(v / 64) or "=") .. (c and letter(v) or "=")
	end
	return table.concat(out)
end

local function paint_welcome(pane)
	if not wezterm.target_triple:find("windows") then return end
	local state = wezterm.GLOBAL
	local owner = state.welcome_pane
	if owner ~= nil and owner ~= pane:pane_id() then return end
	if pane:is_alt_screen_active() then
		-- Vim may be open for hours. Never draw or consume retries on its screen.
		if owner ~= nil and state.welcome_position ~= "alt" then
			state.welcome_position = "alt"
			state.welcome_ticks = 0
		end
		return
	end
	local size = pane:get_dimensions()
	if size.cols < 68 or size.viewport_rows < 15 then return end
	-- ConPTY can also repaint the main screen without forwarding the alt-screen
	-- transition. A changed prompt row catches this, including a quick :q.
	local position = table.concat({size.cols, size.viewport_rows, size.physical_top or 0,
		pane:get_cursor_position().y}, ":")
	if owner ~= nil then
		if state.welcome_position == position then return end
		if state.welcome_pending ~= position then
			state.welcome_pending = position
			state.welcome_ticks = 0
			return -- let the shell finish restoring the prompt before painting
		end
	end
	local tries = (state.welcome_ticks or 0) + 1
	if tries > (owner == nil and 48 or 6) then return end
	state.welcome_ticks = tries
	local lines = {}
	for line in (pane:get_lines_as_text() .. "\n"):gmatch("([^\n]*)\n") do
		lines[#lines+1] = line
		if #lines >= 17 then break end
	end
	for row = 1, 6 do
		local function label(offset, text)
			return (lines[row + offset] or ""):match("^%s+" .. text .. "%s+")
		end
		if (lines[row] or ""):match("^%s+%S+@%S+") and label(2,"OS")
			and label(3,"Kernel") and label(4,"CPU") and label(5,"Shell")
			and label(6,"RAM") and (lines[row+8] or ""):find("●",1,true) then
			if row + 11 > size.viewport_rows then return end
			-- Only use the blank left margin reserved by welcome.sh.
			for y = math.max(1, row-1), math.max(1, row-1) + 10 do
				if (lines[y] or ""):sub(1,24):find("%S") then return end
			end
			local file = io.open(wezterm.home_dir .. "/.config/wezterm/frieren.png", "rb")
			if not file then return end
			local data = file:read("*a")
			file:close()
			if data:sub(1,8) ~= "\137PNG\r\n\26\n" or #data > 1048576 then return end
			pane:inject_output(("\27\55\27[%d;5H\27]1337;File=inline=1;width=20;height=11;preserveAspectRatio=1:%s\7\27\56")
				:format(math.max(1,row-1), png_base64(data)))
			state.welcome_pane = pane:pane_id()
			state.welcome_position = position
			state.welcome_pending = ""
			state.welcome_ticks = 0
			return
		end
	end
end

function M.setup(config)
	local colors = resolve_scheme_colors(config)
	local transparent = "rgba(0, 0, 0, 0)"
	local bar_background = tab_bar_background(colors)
	local username = os.getenv("USER") or os.getenv("LOGNAME") or os.getenv("USERNAME") or "user"
	local active_tab_color = (colors.ansi and colors.ansi[3]) or "#a6da95"

	config.enable_tab_bar = true
	config.hide_tab_bar_if_only_one_tab = false
	config.show_new_tab_button_in_tab_bar = false
	config.show_tab_index_in_tab_bar = false
	config.tab_bar_at_bottom = false
	config.tab_max_width = 35
	config.use_fancy_tab_bar = false

	config.colors = config.colors or {}
	config.colors.tab_bar = {
		background = bar_background,
		active_tab = {
			bg_color = bar_background,
			fg_color = active_tab_color,
			italic = true,
		},
		inactive_tab = {
			bg_color = bar_background,
			fg_color = colors.foreground or "#cad3f5",
		},
		inactive_tab_hover = {
			bg_color = bar_background,
			fg_color = colors.foreground or "#cad3f5",
			italic = false,
		},
		new_tab = {
			bg_color = bar_background,
			fg_color = colors.foreground or "#cad3f5",
		},
		new_tab_hover = {
			bg_color = bar_background,
			fg_color = (colors.indexed and colors.indexed[16]) or colors.foreground or "#cad3f5",
			italic = false,
		},
	}

	wezterm.on("update-status", function(window, pane)
		local ok, err = pcall(paint_welcome, pane)
		if not ok and not wezterm.GLOBAL.welcome_error then
			wezterm.GLOBAL.welcome_error = true
			wezterm.log_error("Welcome image: " .. tostring(err))
		end
		local active_key_table = window:active_key_table()
		local vi_mode = wezterm_vim.current_vi_mode(pane)
		local vi_label = vi_mode
		local stat = "local"
		local bar_background = tab_bar_background(colors)
		local cwd_color = (colors.ansi and colors.ansi[2]) or "#7fa6a8"
		local workspace_color = (colors.ansi and colors.ansi[3]) or "#eed49f"
		local time = wezterm.strftime("%Y-%m-%d %H:%M")
		local vi_color = vi_mode == "N" and ((colors.indexed and colors.indexed[16]) or "#b7bdf8")
			or ((colors.ansi and colors.ansi[6]) or "#8bd5ca")

		if pane_has_ssh_connection(pane) then
			stat = "ssh"
			workspace_color = (colors.ansi and colors.ansi[4]) or "#8aadf4"
		end

		if active_key_table then
			vi_label = active_key_table
			vi_color = (colors.ansi and colors.ansi[2]) or "#a6da95"
		end

		local cwd = pane:get_current_working_dir()
		if cwd then
			if type(cwd) == "userdata" then
				if string.len(cwd.path) > config.tab_max_width then
					cwd = ".." .. string.sub(cwd.path, config.tab_max_width * -1, -1)
				else
					cwd = cwd.path
				end
			end
		else
			cwd = ""
		end

		window:set_right_status(wezterm.format({
			{ Text = " " },
			{ Background = { Color = bar_background } },
			{ Foreground = { Color = cwd_color } },
			{ Text = nerdfonts.ple_left_half_circle_thick },
			{ Background = { Color = cwd_color } },
			{ Foreground = { Color = colors.background or "#1e2030" } },
			{ Text = nerdfonts.md_folder .. " " },
			{ Background = { Color = (colors.ansi and colors.ansi[1]) or "#494d64" } },
			{ Foreground = { Color = colors.foreground or "#cad3f5" } },
			{ Text = " " .. cwd },
			{ Background = { Color = bar_background } },
			{ Foreground = { Color = (colors.ansi and colors.ansi[1]) or "#494d64" } },
			{ Text = nerdfonts.ple_right_half_circle_thick },

			{ Text = " " },
			{ Background = { Color = bar_background } },
			{ Foreground = { Color = (colors.ansi and colors.ansi[7]) or "#91d7e3" } },
			{ Text = nerdfonts.ple_left_half_circle_thick },
			{ Background = { Color = (colors.ansi and colors.ansi[7]) or "#91d7e3" } },
			{ Foreground = { Color = colors.background or "#1e2030" } },
			{ Text = nerdfonts.fa_user .. " " },
			{ Background = { Color = (colors.ansi and colors.ansi[1]) or "#494d64" } },
			{ Foreground = { Color = colors.foreground or "#cad3f5" } },
			{ Text = " " .. username },
			{ Background = { Color = bar_background } },
			{ Foreground = { Color = (colors.ansi and colors.ansi[1]) or "#494d64" } },
			{ Text = nerdfonts.ple_right_half_circle_thick },

			{ Text = " " },
			{ Background = { Color = bar_background } },
			{ Foreground = { Color = vi_color } },
			{ Text = nerdfonts.ple_left_half_circle_thick },
			{ Background = { Color = vi_color } },
			{ Foreground = { Color = (colors.ansi and colors.ansi[1]) or "#494d64" } },
			{ Text = nerdfonts.dev_vim .. " " },
			{ Background = { Color = (colors.ansi and colors.ansi[1]) or "#494d64" } },
			{ Foreground = { Color = colors.foreground or "#cad3f5" } },
			{ Text = " " .. vi_label },
			{ Background = { Color = bar_background } },
			{ Foreground = { Color = (colors.ansi and colors.ansi[1]) or "#494d64" } },
			{ Text = nerdfonts.ple_right_half_circle_thick },

			{ Text = " " },
			{ Background = { Color = bar_background } },
			{ Foreground = { Color = workspace_color } },
			{ Text = nerdfonts.ple_left_half_circle_thick },
			{ Background = { Color = workspace_color } },
			{ Foreground = { Color = colors.background or "#1e2030" } },
			{ Text = nerdfonts.md_remote_desktop .. " " },
			{ Background = { Color = (colors.ansi and colors.ansi[1]) or "#494d64" } },
			{ Foreground = { Color = colors.foreground or "#cad3f5" } },
			{ Text = " " .. stat },
			{ Background = { Color = bar_background } },
			{ Foreground = { Color = (colors.ansi and colors.ansi[1]) or "#494d64" } },
			{ Text = nerdfonts.ple_right_half_circle_thick },

			{ Text = " " },
			{ Background = { Color = bar_background } },
			{ Foreground = { Color = (colors.brights and colors.brights[1]) or "#f5bde6" } },
			{ Text = nerdfonts.ple_left_half_circle_thick },
			{ Background = { Color = (colors.brights and colors.brights[1]) or "#f5bde6" } },
			{ Foreground = { Color = colors.background or "#1e2030" } },
			{ Text = nerdfonts.md_calendar_clock .. " " },
			{ Background = { Color = (colors.ansi and colors.ansi[1]) or "#494d64" } },
			{ Foreground = { Color = colors.foreground or "#cad3f5" } },
			{ Text = " " .. time },
			{ Background = { Color = bar_background } },
			{ Foreground = { Color = (colors.ansi and colors.ansi[1]) or "#494d64" } },
			{ Text = nerdfonts.ple_right_half_circle_thick },
		}))
	end)

	wezterm.on("format-tab-title", function(tab)
		local background = tab_bar_background(colors)
		local pane = tab.active_pane
		local title = F.tab_title(tab)
		local tab_number = tostring(tab.tab_index + 1)
		local command = process_name_from_pane(pane)

		if string.len(title) > config.tab_max_width - 3 then
			title = string.sub(title, 1, config.tab_max_width - 12) .. ".. "
		end

		if tab.is_active then
			title = nerdfonts.dev_terminal .. " " .. title
		end

		if pane.is_zoomed then
			title = nerdfonts.cod_zoom_in .. " " .. title
		end

		if string.match(pane.title, "^Copy mode:") then
			title = nerdfonts.md_content_copy .. " " .. title
		end

		if command then
			if command == "docker" or command == "podman" then
				title = nerdfonts.linux_docker .. " " .. title
			end

			if command == "kind" or command == "kubectl" then
				title = nerdfonts.md_kubernetes .. " " .. title
			end

			if command == "ssh" then
				title = nerdfonts.md_remote_desktop .. " " .. title
			end

			if string.match(command, "^([bh]?)top") then
				title = nerdfonts.md_monitor_eye .. " " .. title
			end

			if string.match(command, "^(n?)vi(m?)") then
				title = nerdfonts.dev_vim .. " " .. title
			end

			if command == "watch" then
				title = nerdfonts.md_eye_outline .. " " .. title
			end
		end

		local has_unseen_output = false
		if not tab.is_active then
			for _, tab_pane in ipairs(tab.panes) do
				if tab_pane.has_unseen_output then
					has_unseen_output = true
					break
				end
			end
		end

		if has_unseen_output then
			title = nerdfonts.md_bell_ring_outline .. " " .. title
		end

		if tab.is_active then
			return {
				{ Background = { Color = background } },
				{ Foreground = { Color = active_tab_color } },
				{ Text = title .. " " },
				{ Background = { Color = active_tab_color } },
				{ Foreground = { Color = colors.background or "#cad3f5" } },
				{ Text = " " .. tab_number },
				{ Background = { Color = background } },
				{ Foreground = { Color = active_tab_color } },
				{ Text = nerdfonts.ple_right_half_circle_thick .. " " },
			}
		end

		return {
			{ Background = { Color = background } },
			{ Foreground = { Color = (colors.ansi and colors.ansi[1]) or "#494d64" } },
			{ Text = nerdfonts.ple_left_half_circle_thick },
			{ Background = { Color = (colors.ansi and colors.ansi[1]) or "#494d64" } },
			{ Foreground = { Color = colors.foreground or "#cad3f5" } },
			{ Text = title .. " " },
			{ Background = { Color = (colors.ansi and colors.ansi[5]) or "#8aadf4" } },
			{ Foreground = { Color = colors.background or "#1e2030" } },
			{ Text = " " .. tab_number },
			{ Background = { Color = background } },
			{ Foreground = { Color = (colors.ansi and colors.ansi[5]) or "#8aadf4" } },
			{ Text = nerdfonts.ple_right_half_circle_thick .. " " },
		}
	end)
end

return M
