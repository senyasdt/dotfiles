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

-- Shared tracks are [row, column, ANSI foreground, eight glyphs].
-- Only touch a complete banner. ConPTY can restore an older frame after Vim.
local fish
local welcome_marker = wezterm.home_dir .. "/.config/wezterm/welcome.disabled"

local function welcome_hidden()
	local f = io.open(welcome_marker, "r")
	if not f then return false end
	f:close()
	return true
end

local function load_fish()
	local dir = wezterm.home_dir .. "/.config/wezterm/"
	local file = assert(io.open(dir .. "goldfish.json", "r"))
	local data = file:read("*a")
	file:close()
	local motion = wezterm.json_parse(data)
	local base = {}
	motion.art = {}
	local colors = {33,36,34,35,31}
	for line in io.lines(dir .. "goldfish.txt") do
		motion.art[#base+1] = line:gsub("%c",""):gsub("%$([1-5])",function(n)
			return "\27[1;" .. colors[tonumber(n)] .. "m"
		end)
		base[#base+1] = (line:gsub("\r$", ""):gsub("%$[1-5]", "") .. (" "):rep(24)):sub(1,24)
	end
	assert(#base == 16)
	motion.frames = {}
	for i = 1, 8 do
		local rows = {table.unpack(base)}
		for _, t in ipairs(motion.tracks) do
			local y, x, ch = t[1], t[2], t[4]:sub(i,i)
			assert(x >= 1 and x <= 24 and ch:match("^[ -~]$") and t[3] >= 31 and t[3] <= 36)
			rows[y] = rows[y]:sub(1,x-1) .. ch .. rows[y]:sub(x+1)
		end
		motion.frames[i] = table.concat(rows)
	end
	return motion
end

local function animate_fish(pane)
	local state = wezterm.GLOBAL
	local key = "goldfish_" .. pane:pane_id()
	local start = state[key]
	if start == -1 or pane:is_alt_screen_active() then return end
	if state[key.."_saved"] and welcome_hidden() then return end
	local now = tonumber(wezterm.strftime("%s%3f"))
	if not now then return end
	local size = pane:get_dimensions()
	if size.cols < 68 or size.viewport_rows < 19 then return end
	local lines = {}
	for line in (pane:get_lines_as_text() .. "\n"):gmatch("([^\n]*)\n") do
		lines[#lines+1] = line
		if #lines >= 20 then break end
	end
	local saved = state[key.."_saved"]
	if saved then
		state[key.."_saved"] = nil
		if size.cols ~= saved.cols or (size.physical_top or 0) ~= saved.origin
			or pane:get_cursor_position().y < saved.top+15 then return end
		for i = saved.top, saved.top+15 do
			if not lines[i] or lines[i]:find("%S") then return end
		end
		pane:inject_output(saved.output)
		return
	end
	local top
	for i = 1, 5 do
		if (lines[i+6] or ""):sub(29):match("^OS%s+") and (lines[i+7] or ""):sub(29):match("^Kernel%s+")
			and (lines[i+10] or ""):sub(29):match("^RAM%s+") then top = i; break end
	end
	if not top then
		-- Allow time for the first login or a short ConPTY repaint.
		local misses = (state[key.."_miss"] or 0) + 1
		state[key.."_miss"] = misses
		if misses >= 40 then state[key] = -1 end
		return
	end
	if #lines < top+15 or pane:get_cursor_position().y < top+15 then return end
	fish = fish or load_fish()
	local rows = {}
	for i = top, top+15 do rows[#rows+1] = (lines[i] .. (" "):rep(26)):sub(3,26) end
	local banner = table.concat(rows)
	local current
	for i, frame in ipairs(fish.frames) do if frame == banner then current = i; break end end
	if not current then return end
	if welcome_hidden() then
		-- Only erase verified welcome rows. Never replay escape sequences from the pane.
		local clear, restore = {"\27".."7"}, {"\27".."7"}
		for j = 1,16 do
			local pos = ("\27[%d;1H"):format(top+j-1)
			local info = lines[top+j-1]:sub(29):gsub("%c","")
			if j == 5 then
				info = "\27[36m"..info
			elseif j >= 7 and j <= 11 then
				info = "\27[34m"..info:sub(1,8).."\27[0m"..info:sub(9)
			elseif j == 13 then
				info = ""
				for c = 8,1,-1 do info = info.."\27[38;5;"..c.."m● " end
			elseif info:find("%S") then return end
			clear[#clear+1] = pos.."\27[2K"
			restore[#restore+1] = pos.."  "..fish.art[j].."\27[0m\27[29G"..info.."\27[0m"
		end
		state[key.."_saved"] = {top=top, cols=size.cols, origin=size.physical_top or 0,
			output=table.concat(restore).."\27".."8"}
		pane:inject_output(table.concat(clear).."\27".."8")
		return
	end
	if not start then start = now; state[key] = now end
	local index = math.floor((now-start)/fish.frameMs) % 8 + 1
	if current == index then return end
	local out = { "\27" .. "7" }
	for _, t in ipairs(fish.tracks) do
		local ch = t[4]:sub(index,index)
		if t[4]:sub(current,current) ~= ch then
			out[#out+1] = ("\27[%d;%dH\27[1;%dm%s"):format(top+t[1]-1, 2+t[2], t[3], ch)
		end
	end
	out[#out+1] = "\27" .. "8"
	pane:inject_output(table.concat(out))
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

	wezterm.on("toggle-welcome", function(window, pane)
		local enable = welcome_hidden()
		local ok, err
		if enable then
			ok, err = os.remove(welcome_marker)
		else
			local f
			f, err = io.open(welcome_marker, "w")
			if f then ok, err = f:close() end
		end
		if not ok then
			window:toast_notification("WezTerm", tostring(err), nil, 3000)
			return
		end
		window:toast_notification("WezTerm", enable and "Заставка включена" or "Заставка отключена", nil, 1500)
		animate_fish(pane)
	end)

	wezterm.on("update-status", function(window, pane)
		local ok, err = pcall(animate_fish, pane)
		if not ok and not wezterm.GLOBAL.fish_error then
			wezterm.GLOBAL.fish_error = true
			wezterm.log_error("Goldfish: " .. tostring(err))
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
